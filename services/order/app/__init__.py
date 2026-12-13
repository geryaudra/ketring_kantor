"""Layanan Pesanan: pesanan ketring mingguan (5 hari kerja) + orkestrator Saga."""
import json
import os
import threading
import time
import uuid
from datetime import date, timedelta

from flask import Flask, Response, g, jsonify, request

from platform_kit.clock import today
from platform_kit.db import connect
from platform_kit.events import build_bus, make_event
from platform_kit.logging_utils import init_observability
from platform_kit.resilience import CircuitBreaker, CircuitOpenError, ServiceClient, ServiceUnavailable

from . import rules

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders(
  id TEXT PRIMARY KEY, user_id TEXT NOT NULL, company_name TEXT, delivery_address TEXT NOT NULL,
  week_start TEXT NOT NULL, status TEXT NOT NULL, payment_method TEXT NOT NULL,
  subtotal INTEGER NOT NULL, discount INTEGER NOT NULL, total_amount INTEGER NOT NULL,
  full_week INTEGER NOT NULL, failure_reason TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS order_lines(
  id INTEGER PRIMARY KEY AUTOINCREMENT, order_id TEXT NOT NULL REFERENCES orders(id),
  delivery_date TEXT NOT NULL, menu_id INTEGER NOT NULL, menu_name TEXT NOT NULL,
  unit_price INTEGER NOT NULL, qty INTEGER NOT NULL, time_slot TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS saga_steps(
  id INTEGER PRIMARY KEY AUTOINCREMENT, order_id TEXT NOT NULL, step TEXT NOT NULL,
  status TEXT NOT NULL, detail TEXT, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS idempotency(
  user_id TEXT NOT NULL, key TEXT NOT NULL, order_id TEXT NOT NULL, PRIMARY KEY(user_id, key));
CREATE TABLE IF NOT EXISTS outbox(
  id INTEGER PRIMARY KEY AUTOINCREMENT, payload TEXT NOT NULL, created_at TEXT NOT NULL, sent_at TEXT);
CREATE INDEX IF NOT EXISTS ix_lines_date ON order_lines(delivery_date);
CREATE INDEX IF NOT EXISTS ix_orders_user ON orders(user_id, week_start);
"""
DEFAULT_SLOTS = "11:30-12:00,12:00-12:30,12:30-13:00"


def jbody(resp):
    try:
        return resp.json()
    except ValueError:
        return {}


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())


def create_app(config: dict | None = None) -> Flask:
    cfg = {
        "DB_PATH": os.environ.get("ORDER_DB_PATH", "order.db"),
        "INTERNAL_TOKEN": os.environ.get("INTERNAL_TOKEN"),
        "CATALOG_URL": os.environ.get("CATALOG_URL", "http://catalog:5000"),
        "PAYMENT_URL": os.environ.get("PAYMENT_URL", "http://payment:5000"),
        "REDIS_URL": os.environ.get("REDIS_URL"),
        "MIN_LEAD_DAYS": int(os.environ.get("MIN_LEAD_DAYS", "1")),
        "WEEKLY_DISCOUNT_PERCENT": int(os.environ.get("WEEKLY_DISCOUNT_PERCENT", "5")),
        "TIME_SLOTS": os.environ.get("TIME_SLOTS", DEFAULT_SLOTS).split(","),
        "HTTP_TIMEOUT": float(os.environ.get("HTTP_TIMEOUT", "2.0")),
        "HTTP_RETRIES": int(os.environ.get("HTTP_RETRIES", "2")),
        "BACKOFF_BASE": float(os.environ.get("BACKOFF_BASE", "0.2")),
        "START_RELAY": os.environ.get("START_RELAY", "1") == "1",
        "BUS": None,
        "SLEEP": time.sleep,
    }
    cfg.update(config or {})
    app = Flask(__name__)
    app.config.update(cfg)
    log = init_observability(app, "order", cfg["INTERNAL_TOKEN"])
    metrics = app.extensions["metrics"]
    db = connect(cfg["DB_PATH"])
    db.executescript(SCHEMA)
    bus = cfg["BUS"] or build_bus(cfg["REDIS_URL"])
    app.extensions.update(db=db, bus=bus)

    def mk_client(name, url):
        return ServiceClient(
            name, url, internal_token=cfg["INTERNAL_TOKEN"], timeout=cfg["HTTP_TIMEOUT"],
            retries=cfg["HTTP_RETRIES"], backoff_base=cfg["BACKOFF_BASE"], sleep=cfg["SLEEP"],
            breaker=CircuitBreaker(name, failure_threshold=5, reset_timeout=10))

    catalog = mk_client("catalog", cfg["CATALOG_URL"])
    payment = mk_client("payment", cfg["PAYMENT_URL"])
    app.extensions.update(catalog=catalog, payment=payment)

    # ---------- util ----------
    def step(order_id, name, status, detail=None):
        db.execute("INSERT INTO saga_steps(order_id,step,status,detail,at) VALUES(?,?,?,?,?)",
                   (order_id, name, status, json.dumps(detail) if detail else None, _now()))
        log.info(f"saga {name} {status}", extra={"fields": {"order_id": order_id, "step": name, "status": status}})

    def set_status(order_id, status, reason=None):
        db.execute("UPDATE orders SET status=?, failure_reason=COALESCE(?, failure_reason), updated_at=? WHERE id=?",
                   (status, reason, _now(), order_id))

    def enqueue(event_type, data):
        ev = make_event(event_type, data, trace_id=g.get("trace_id"))
        db.execute("INSERT INTO outbox(payload,created_at) VALUES(?,?)", (json.dumps(ev), _now()))

    def flush_outbox():
        sent = 0
        for r in db.execute("SELECT id,payload FROM outbox WHERE sent_at IS NULL ORDER BY id LIMIT 100").fetchall():
            try:
                bus.publish(json.loads(r["payload"]))
            except Exception as exc:
                metrics.inc("outbox_publish_errors_total")
                log.warning(f"outbox publish gagal, akan dicoba lagi: {exc}")
                break
            db.execute("UPDATE outbox SET sent_at=? WHERE id=?", (_now(), r["id"]))
            sent += 1
        return sent

    def safe_flush():
        try:
            flush_outbox()
        except Exception as exc:  # event tertunda tidak boleh menggagalkan request
            log.warning(f"flush outbox gagal: {exc}")

    def order_dict(order_id, with_steps=True):
        o = db.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
        if not o:
            return None
        d = {k: o[k] for k in o.keys()}
        d["full_week"] = bool(d["full_week"])
        d["lines"] = [
            {"date": r["delivery_date"], "menu_id": r["menu_id"], "menu_name": r["menu_name"],
             "unit_price": r["unit_price"], "qty": r["qty"], "time_slot": r["time_slot"]}
            for r in db.execute("SELECT * FROM order_lines WHERE order_id=? ORDER BY delivery_date, id", (order_id,))]
        if with_steps:
            d["saga"] = [{"step": r["step"], "status": r["status"], "at": r["at"]}
                         for r in db.execute("SELECT * FROM saga_steps WHERE order_id=? ORDER BY id", (order_id,))]
        return d

    def items_for(order):
        return [{"menu_id": ln["menu_id"], "date": ln["date"], "qty": ln["qty"]} for ln in order["lines"]]

    # ---------- kompensasi ----------
    def compensate(order_id, refund: bool, final_status, reason):
        """Jalankan compensating transaction. Jika gagal -> COMPENSATION_PENDING (dicoba ulang oleh reconcile)."""
        ok = True
        try:
            r = catalog.post("/v1/stock/release", json={"order_id": order_id})
            ok &= r.status_code == 200
            step(order_id, "release_stock", "OK" if r.status_code == 200 else "FAILED")
        except (ServiceUnavailable, CircuitOpenError) as exc:
            ok = False
            step(order_id, "release_stock", "FAILED", {"error": str(exc)})
        if refund:
            try:
                r = payment.post(f"/v1/payments/{order_id}/refund")
                ok &= r.status_code == 200
                step(order_id, "refund_payment", "OK" if r.status_code == 200 else "FAILED")
            except (ServiceUnavailable, CircuitOpenError) as exc:
                ok = False
                step(order_id, "refund_payment", "FAILED", {"error": str(exc)})
        if ok:
            set_status(order_id, final_status, reason)
        else:
            set_status(order_id, "COMPENSATION_PENDING", reason)
            metrics.inc("saga_compensation_pending_total")
        return ok

    # ---------- POST /v1/orders ----------
    @app.post("/v1/orders")
    def create_order():
        user_id = request.headers.get("X-User-Id")
        if not user_id:
            return jsonify(error="missing_user", message="Header X-User-Id wajib"), 400
        body = request.get_json(silent=True) or {}
        idem = request.headers.get("Idempotency-Key")
        if idem:
            ex = db.execute("SELECT order_id FROM idempotency WHERE user_id=? AND key=?", (user_id, idem)).fetchone()
            if ex:
                return jsonify(order_dict(ex["order_id"]) | {"idempotent_replay": True}), 200
        address = (body.get("delivery_address") or "").strip()
        method = body.get("payment_method")
        lines, week_start, errors = rules.validate_lines(body, today(), cfg["MIN_LEAD_DAYS"], cfg["TIME_SLOTS"])
        if not address:
            errors.append("delivery_address wajib")
        if not method:
            errors.append("payment_method wajib")
        if errors:
            return jsonify(error="validation_error", message="Permintaan tidak valid", details=errors), 422

        # 0) harga resmi dari Katalog (baca saja; belum ada data yang tersimpan)
        try:
            q = catalog.post("/v1/quote", json={"items": [
                {"menu_id": ln["menu_id"], "date": ln["date"], "qty": ln["qty"]} for ln in lines]})
        except (ServiceUnavailable, CircuitOpenError) as exc:
            metrics.inc("order_rejected_catalog_unavailable_total")
            return jsonify(error="catalog_unavailable", message="Katalog sedang tidak tersedia, coba lagi",
                           detail=str(exc)), 503
        if q.status_code == 409:
            return jsonify(error="unavailable", message="Sebagian menu tidak tersedia",
                           problems=jbody(q).get("problems")), 409
        if q.status_code != 200:
            return jsonify(error="quote_failed", message="Gagal menghitung harga"), 502
        priced = {(i["date"], i["menu_id"]): i for i in jbody(q)["items"]}
        for ln in lines:
            p = priced[(ln["date"], ln["menu_id"])]
            ln["menu_name"], ln["unit_price"] = p["name"], p["unit_price"]
        full = rules.is_full_week(lines, week_start)
        subtotal, discount, total = rules.price(lines, full, cfg["WEEKLY_DISCOUNT_PERCENT"])

        # 1) simpan pesanan PENDING (transaksi lokal)
        order_id = uuid.uuid4().hex
        now = _now()
        db.execute("BEGIN IMMEDIATE")
        try:
            db.execute(
                "INSERT INTO orders(id,user_id,company_name,delivery_address,week_start,status,payment_method,"
                "subtotal,discount,total_amount,full_week,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (order_id, user_id, body.get("company_name"), address, week_start.isoformat(), "PENDING", method,
                 subtotal, discount, total, int(full), now, now))
            db.executemany(
                "INSERT INTO order_lines(order_id,delivery_date,menu_id,menu_name,unit_price,qty,time_slot) VALUES(?,?,?,?,?,?,?)",
                [(order_id, ln["date"], ln["menu_id"], ln["menu_name"], ln["unit_price"], ln["qty"], ln["time_slot"])
                 for ln in lines])
            if idem:
                db.execute("INSERT INTO idempotency(user_id,key,order_id) VALUES(?,?,?)", (user_id, idem, order_id))
            db.execute("COMMIT")
        except Exception:
            db.execute("ROLLBACK")
            raise
        step(order_id, "create_order", "OK")
        order = order_dict(order_id, with_steps=False)

        # 2) reservasi stok
        try:
            r = catalog.post("/v1/stock/reserve", json={"order_id": order_id, "items": items_for(order)})
        except (ServiceUnavailable, CircuitOpenError) as exc:
            step(order_id, "reserve_stock", "FAILED", {"error": str(exc)})
            compensate(order_id, refund=False, final_status="CANCELLED", reason="CATALOG_UNAVAILABLE")
            safe_flush()
            return jsonify(order_dict(order_id) | {"error": "catalog_unavailable"}), 503
        if r.status_code != 201 and r.status_code != 200:
            step(order_id, "reserve_stock", "REJECTED", jbody(r))
            set_status(order_id, "REJECTED", "STOCK_UNAVAILABLE")
            enqueue("order.rejected", {"order_id": order_id, "user_id": user_id, "reason": "STOCK_UNAVAILABLE"})
            safe_flush()
            return jsonify(order_dict(order_id) | {"error": "stock_unavailable"}), 409
        step(order_id, "reserve_stock", "OK")
        set_status(order_id, "STOCK_RESERVED")

        # 3) pembayaran
        try:
            p = payment.post("/v1/payments", json={"order_id": order_id, "user_id": user_id,
                                                   "amount": total, "method": method})
        except (ServiceUnavailable, CircuitOpenError) as exc:
            step(order_id, "charge_payment", "UNKNOWN", {"error": str(exc)})
            compensate(order_id, refund=True, final_status="CANCELLED", reason="PAYMENT_UNAVAILABLE")
            enqueue("order.cancelled", {"order_id": order_id, "user_id": user_id, "reason": "PAYMENT_UNAVAILABLE"})
            safe_flush()
            return jsonify(order_dict(order_id) | {"error": "payment_unavailable"}), 503
        if p.status_code == 402:
            reason = jbody(p).get("failure_reason", "DECLINED")
            step(order_id, "charge_payment", "FAILED", {"reason": reason})
            compensate(order_id, refund=False, final_status="CANCELLED", reason="PAYMENT_FAILED")
            enqueue("payment.failed", {"order_id": order_id, "user_id": user_id, "reason": reason})
            enqueue("order.cancelled", {"order_id": order_id, "user_id": user_id, "reason": "PAYMENT_FAILED"})
            safe_flush()
            return jsonify(order_dict(order_id) | {"error": "payment_failed"}), 402
        if p.status_code not in (200, 201):
            step(order_id, "charge_payment", "FAILED", {"status": p.status_code})
            compensate(order_id, refund=True, final_status="CANCELLED", reason="PAYMENT_ERROR")
            safe_flush()
            return jsonify(order_dict(order_id) | {"error": "payment_error"}), 502
        step(order_id, "charge_payment", "OK")

        # 4) konfirmasi + event (status dan outbox dalam satu transaksi)
        db.execute("BEGIN IMMEDIATE")
        set_status(order_id, "CONFIRMED")
        final = order_dict(order_id, with_steps=False)
        enqueue("order.confirmed", {
            "order_id": order_id, "user_id": user_id, "company_name": final["company_name"],
            "delivery_address": final["delivery_address"], "week_start": final["week_start"],
            "total_amount": final["total_amount"],
            "lines": [{"date": ln["date"], "menu_id": ln["menu_id"], "menu_name": ln["menu_name"],
                       "qty": ln["qty"], "time_slot": ln["time_slot"]} for ln in final["lines"]]})
        db.execute("COMMIT")
        step(order_id, "confirm_order", "OK")
        metrics.inc("orders_confirmed_total")
        safe_flush()
        return jsonify(order_dict(order_id)), 201

    # ---------- baca ----------
    def can_see(order):
        role = request.headers.get("X-User-Role")
        return role == "admin" or request.headers.get("X-User-Id") == order["user_id"]

    @app.get("/v1/orders/<order_id>")
    def get_order(order_id):
        o = order_dict(order_id)
        if not o or not can_see(o):
            return jsonify(error="order_not_found", message="Pesanan tidak ditemukan"), 404
        return jsonify(o)

    @app.get("/v1/orders")
    def list_orders():
        role = request.headers.get("X-User-Role")
        uid = request.args.get("user_id") if role == "admin" and request.args.get("user_id") else request.headers.get("X-User-Id")
        if not uid:
            return jsonify(error="missing_user", message="Header X-User-Id wajib"), 400
        rows = db.execute("SELECT id FROM orders WHERE user_id=? ORDER BY created_at DESC, rowid DESC LIMIT 50", (uid,)).fetchall()
        return jsonify(items=[order_dict(r["id"], with_steps=False) for r in rows])

    @app.get("/v1/schedule")
    def schedule():
        """Kalender pengantaran Senin-Jumat milik pengguna (hanya pesanan CONFIRMED)."""
        uid = request.headers.get("X-User-Id")
        ws = rules.parse_date(request.args.get("week_start"))
        if not uid or not ws or ws.weekday() != 0:
            return jsonify(error="invalid_request", message="X-User-Id dan week_start (hari Senin) wajib"), 400
        days = []
        for i in range(5):
            d = (ws + timedelta(days=i)).isoformat()
            rows = db.execute(
                "SELECT l.*, o.id oid, o.delivery_address FROM order_lines l JOIN orders o ON o.id=l.order_id "
                "WHERE o.user_id=? AND o.status='CONFIRMED' AND l.delivery_date=? ORDER BY l.time_slot", (uid, d)).fetchall()
            days.append({"date": d, "weekday": ["Senin", "Selasa", "Rabu", "Kamis", "Jumat"][i],
                         "deliveries": [{"order_id": r["oid"], "menu_id": r["menu_id"], "menu_name": r["menu_name"],
                                         "qty": r["qty"], "time_slot": r["time_slot"],
                                         "address": r["delivery_address"]} for r in rows]})
        covered = sum(1 for d in days if d["deliveries"])
        return jsonify(user_id=uid, week_start=ws.isoformat(), days=days, days_covered=covered)

    @app.get("/v1/kitchen/daily")
    def kitchen_daily():
        """Rekap produksi harian untuk UMKM (admin): jumlah porsi per menu dan per slot antar."""
        if request.headers.get("X-User-Role") != "admin":
            return jsonify(error="forbidden", message="Khusus admin"), 403
        d = rules.parse_date(request.args.get("date"))
        if not d:
            return jsonify(error="invalid_date", message="date wajib YYYY-MM-DD"), 400
        rows = db.execute(
            "SELECT l.menu_id, l.menu_name, l.time_slot, SUM(l.qty) qty, COUNT(DISTINCT o.id) orders "
            "FROM order_lines l JOIN orders o ON o.id=l.order_id WHERE o.status='CONFIRMED' AND l.delivery_date=? "
            "GROUP BY l.menu_id, l.menu_name, l.time_slot ORDER BY l.time_slot, l.menu_id", (d.isoformat(),)).fetchall()
        per_menu = {}
        for r in rows:
            per_menu[r["menu_name"]] = per_menu.get(r["menu_name"], 0) + r["qty"]
        return jsonify(date=d.isoformat(), total_portions=sum(per_menu.values()), per_menu=per_menu,
                       per_slot=[{k: r[k] for k in r.keys()} for r in rows])

    # ---------- pembatalan oleh pelanggan ----------
    @app.post("/v1/orders/<order_id>/cancel")
    def cancel(order_id):
        o = order_dict(order_id, with_steps=False)
        if not o or not can_see(o):
            return jsonify(error="order_not_found", message="Pesanan tidak ditemukan"), 404
        if o["status"] != "CONFIRMED":
            return jsonify(error="invalid_state", message=f"Pesanan berstatus {o['status']}, tidak dapat dibatalkan"), 409
        first = min(date.fromisoformat(ln["date"]) for ln in o["lines"])
        if first < today() + timedelta(days=cfg["MIN_LEAD_DAYS"]):
            return jsonify(error="cancel_window_closed",
                           message=f"Pembatalan maksimal H-{cfg['MIN_LEAD_DAYS']} sebelum pengantaran pertama"), 409
        ok = compensate(order_id, refund=True, final_status="CANCELLED", reason="USER_CANCELLED")
        if ok:
            enqueue("order.cancelled", {"order_id": order_id, "user_id": o["user_id"],
                                        "reason": "USER_CANCELLED", "refund": True})
            safe_flush()
            return jsonify(order_dict(order_id)), 200
        return jsonify(order_dict(order_id) | {"message": "Pembatalan diproses, pengembalian dana menyusul"}), 202

    # ---------- rekonsiliasi kompensasi tertunda ----------
    def reconcile():
        fixed = 0
        for r in db.execute("SELECT id, failure_reason, payment_method FROM orders WHERE status='COMPENSATION_PENDING'").fetchall():
            needs_refund = r["failure_reason"] in ("USER_CANCELLED", "PAYMENT_UNAVAILABLE", "PAYMENT_ERROR")
            if compensate(r["id"], refund=needs_refund, final_status="CANCELLED", reason=r["failure_reason"]):
                fixed += 1
        return fixed

    @app.post("/v1/admin/reconcile")
    def reconcile_endpoint():
        if request.headers.get("X-User-Role") != "admin":
            return jsonify(error="forbidden", message="Khusus admin"), 403
        fixed = reconcile()
        safe_flush()
        return jsonify(reconciled=fixed)

    @app.get("/v1/openapi.yaml")
    def openapi():
        path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "openapi.yaml")
        with open(path, encoding="utf-8") as f:
            return Response(f.read(), mimetype="application/yaml")

    app.extensions["flush_outbox"] = flush_outbox
    app.extensions["reconcile"] = reconcile

    if cfg["START_RELAY"]:
        def relay():
            while True:
                time.sleep(2)
                try:
                    flush_outbox()
                    reconcile()
                except Exception as exc:
                    log.warning(f"relay error: {exc}")
        threading.Thread(target=relay, daemon=True, name="outbox-relay").start()

    return app
