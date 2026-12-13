"""Layanan Notifikasi: mengonsumsi event (Redis Streams) dan mengirim pemberitahuan (disimulasikan lewat log)."""
import os
import threading
import time

from flask import Flask, Response, jsonify, request

from platform_kit.clock import today
from platform_kit.db import connect
from platform_kit.events import build_bus, consume_forever
from platform_kit.logging_utils import init_observability

SCHEMA = """
CREATE TABLE IF NOT EXISTS notifications(
  id INTEGER PRIMARY KEY AUTOINCREMENT, dedupe_key TEXT UNIQUE NOT NULL, kind TEXT NOT NULL,
  user_id TEXT, channel TEXT NOT NULL DEFAULT 'log', message TEXT NOT NULL, order_id TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS deliveries(
  order_id TEXT NOT NULL, user_id TEXT NOT NULL, delivery_date TEXT NOT NULL, menu_name TEXT NOT NULL,
  qty INTEGER NOT NULL, time_slot TEXT, address TEXT, status TEXT NOT NULL DEFAULT 'ACTIVE',
  PRIMARY KEY(order_id, delivery_date, menu_name));
"""
HANDLED = {"order.confirmed", "order.cancelled", "order.rejected", "payment.failed"}


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())


def create_app(config: dict | None = None) -> Flask:
    cfg = {
        "DB_PATH": os.environ.get("NOTIFICATION_DB_PATH", "notification.db"),
        "INTERNAL_TOKEN": os.environ.get("INTERNAL_TOKEN"),
        "REDIS_URL": os.environ.get("REDIS_URL"),
        "START_CONSUMER": os.environ.get("START_CONSUMER", "1") == "1",
        "BUS": None,
    }
    cfg.update(config or {})
    app = Flask(__name__)
    app.config.update(cfg)
    log = init_observability(app, "notification", cfg["INTERNAL_TOKEN"])
    metrics = app.extensions["metrics"]
    db = connect(cfg["DB_PATH"])
    db.executescript(SCHEMA)
    bus = cfg["BUS"] or build_bus(cfg["REDIS_URL"])
    app.extensions.update(db=db, bus=bus)

    def notify(dedupe_key, kind, user_id, message, order_id=None):
        """Simpan + 'kirim' (log). Idempoten lewat dedupe_key (event bisa terkirim >1 kali)."""
        cur = db.execute(
            "INSERT OR IGNORE INTO notifications(dedupe_key,kind,user_id,message,order_id,created_at) VALUES(?,?,?,?,?,?)",
            (dedupe_key, kind, user_id, message, order_id, _now()))
        if cur.rowcount:
            metrics.inc("notifications_sent_total")
            log.info("NOTIF terkirim", extra={"fields": {"kind": kind, "user_id": user_id, "message": message}})
        return bool(cur.rowcount)

    def handle(event: dict):
        """Tolerant reader: abaikan tipe/field yang tidak dikenal, jangan gagal karena field opsional."""
        etype, data, eid = event.get("type"), event.get("data") or {}, event.get("event_id")
        if etype not in HANDLED or not eid:
            return
        uid, oid = data.get("user_id"), data.get("order_id")
        if etype == "order.confirmed":
            lines = data.get("lines") or []
            for ln in lines:
                db.execute(
                    "INSERT OR REPLACE INTO deliveries(order_id,user_id,delivery_date,menu_name,qty,time_slot,address,status)"
                    " VALUES(?,?,?,?,?,?,?, 'ACTIVE')",
                    (oid, uid, ln.get("date"), ln.get("menu_name", "?"), ln.get("qty", 1), ln.get("time_slot"),
                     data.get("delivery_address")))
            notify(eid, etype, uid, f"Pesanan {oid[:8]} terkonfirmasi: {len(lines)} pengantaran, total Rp{data.get('total_amount', 0):,}".replace(",", "."), oid)
        elif etype == "order.cancelled":
            db.execute("UPDATE deliveries SET status='CANCELLED' WHERE order_id=?", (oid,))
            notify(eid, etype, uid, f"Pesanan {oid[:8]} dibatalkan ({data.get('reason', '-')})", oid)
        elif etype == "payment.failed":
            notify(eid, etype, uid, f"Pembayaran pesanan {oid[:8]} gagal ({data.get('reason', '-')}). Silakan coba metode lain.", oid)
        elif etype == "order.rejected":
            notify(eid, etype, uid, f"Pesanan {oid[:8]} ditolak: stok menu tidak mencukupi.", oid)
        metrics.inc("events_processed_total")

    app.extensions["handle"] = handle

    @app.get("/v1/notifications")
    def list_notifications():
        uid = request.args.get("user_id") or request.headers.get("X-User-Id")
        if not uid:
            return jsonify(error="missing_user", message="user_id wajib"), 400
        rows = db.execute("SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 50", (uid,)).fetchall()
        return jsonify(items=[{k: r[k] for k in r.keys() if k != "dedupe_key"} for r in rows])

    @app.post("/v1/reminders/run")
    def run_reminders():
        """Kirim pengingat H-0 untuk semua pengantaran aktif pada tanggal tertentu (dipicu penjadwal/cron)."""
        d = (request.get_json(silent=True) or {}).get("date") or today().isoformat()
        sent = 0
        for r in db.execute("SELECT * FROM deliveries WHERE delivery_date=? AND status='ACTIVE'", (d,)).fetchall():
            msg = f"Pengingat: {r['qty']}x {r['menu_name']} diantar hari ini {r['time_slot']} ke {r['address']}"
            sent += notify(f"reminder:{r['order_id']}:{d}:{r['menu_name']}", "delivery.reminder", r["user_id"], msg, r["order_id"])
        return jsonify(date=d, reminders_sent=sent)

    @app.get("/v1/openapi.yaml")
    def openapi():
        path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "openapi.yaml")
        with open(path, encoding="utf-8") as f:
            return Response(f.read(), mimetype="application/yaml")

    if cfg["START_CONSUMER"]:
        stop = threading.Event()
        app.extensions["stop"] = stop
        threading.Thread(target=consume_forever, args=(bus, handle, stop, log), daemon=True,
                         name="event-consumer").start()
    return app
