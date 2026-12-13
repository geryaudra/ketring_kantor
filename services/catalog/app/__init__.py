"""Layanan Katalog: menu, harga, kuota harian, dan reservasi stok per tanggal pengantaran."""
import os
from datetime import date

from flask import Flask, Response, jsonify, request

from platform_kit.clock import today
from platform_kit.db import connect
from platform_kit.logging_utils import init_observability

SCHEMA = """
CREATE TABLE IF NOT EXISTS menus(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, description TEXT, category TEXT NOT NULL,
  price INTEGER NOT NULL CHECK(price > 0), daily_quota INTEGER NOT NULL CHECK(daily_quota >= 0),
  tags TEXT DEFAULT '', active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS reservations(
  order_id TEXT NOT NULL, delivery_date TEXT NOT NULL, menu_id INTEGER NOT NULL,
  qty INTEGER NOT NULL CHECK(qty > 0), status TEXT NOT NULL DEFAULT 'RESERVED',
  created_at TEXT NOT NULL, PRIMARY KEY(order_id, delivery_date, menu_id));
CREATE INDEX IF NOT EXISTS ix_res_date_menu ON reservations(delivery_date, menu_id, status);
"""

SEED = [
    ("Nasi Ayam Bakar Madu", "Ayam bakar madu, lalap, sambal terasi", "nasi-ayam", 28000, 60, "halal"),
    ("Nasi Ayam Geprek", "Ayam crispy geprek level 1-3, tahu, tempe", "nasi-ayam", 25000, 60, "halal,pedas"),
    ("Nasi Gudeg Ayam", "Gudeg Jogja, ayam suwir, telur pindang, krecek", "nasi-tradisional", 27000, 40, "halal"),
    ("Nasi Rawon Daging", "Rawon daging sapi, telur asin, tauge, kerupuk", "nasi-tradisional", 32000, 30, "halal"),
    ("Soto Ayam Komplit", "Soto ayam kuah bening, nasi, perkedel, emping", "berkuah", 24000, 50, "halal"),
    ("Pepes Ikan Kembung", "Pepes ikan kembung, nasi, lalap, sambal dadak", "nasi-ikan", 29000, 30, "halal,seafood"),
    ("Gado-gado Lontong", "Sayuran rebus, lontong, bumbu kacang, kerupuk", "sayur", 22000, 40, "vegetarian,halal"),
    ("Nasi Tahu Tempe Bacem", "Tahu-tempe bacem, tumis kangkung, sambal", "sayur", 21000, 40, "vegetarian,halal"),
    ("Nasi Capcay Ayam", "Capcay kuah, ayam goreng, nasi putih, acar", "nasi-ayam", 26000, 40, "halal"),
    ("Nasi Kuning Komplit", "Nasi kuning, ayam suwir, telur, orek tempe", "nasi-tradisional", 25000, 40, "halal"),
    ("Sate Ayam Lontong", "10 tusuk sate ayam, lontong, bumbu kacang", "sate", 30000, 30, "halal"),
    ("Salad Buah & Telur", "Salad sayur, telur rebus, dressing yogurt", "ringan", 23000, 25, "vegetarian,halal,rendah-kalori"),
]


def _menu_row(r):
    return {
        "id": r["id"], "name": r["name"], "description": r["description"],
        "category": r["category"], "price": r["price"], "daily_quota": r["daily_quota"],
        "tags": [t for t in (r["tags"] or "").split(",") if t], "active": bool(r["active"]),
    }


def _parse_date(s):
    try:
        return date.fromisoformat(s)
    except (TypeError, ValueError):
        return None


def create_app(config: dict | None = None) -> Flask:
    cfg = {
        "DB_PATH": os.environ.get("CATALOG_DB_PATH", "catalog.db"),
        "INTERNAL_TOKEN": os.environ.get("INTERNAL_TOKEN"),
    }
    cfg.update(config or {})
    app = Flask(__name__)
    app.config.update(cfg)
    init_observability(app, "catalog", cfg["INTERNAL_TOKEN"])

    db = connect(cfg["DB_PATH"])
    db.executescript(SCHEMA)
    if db.execute("SELECT COUNT(*) c FROM menus").fetchone()["c"] == 0:
        db.executemany(
            "INSERT INTO menus(name,description,category,price,daily_quota,tags) VALUES(?,?,?,?,?,?)",
            SEED,
        )
    app.extensions["db"] = db

    def reserved_map(d: str):
        rows = db.execute(
            "SELECT menu_id, SUM(qty) q FROM reservations WHERE delivery_date=? AND status='RESERVED' GROUP BY menu_id",
            (d,),
        ).fetchall()
        return {r["menu_id"]: r["q"] for r in rows}

    @app.get("/v1/menus")
    def list_menus():
        rows = db.execute("SELECT * FROM menus WHERE active=1 ORDER BY id").fetchall()
        tag = request.args.get("tag")
        items = [_menu_row(r) for r in rows]
        if tag:
            items = [m for m in items if tag in m["tags"]]
        return jsonify(items=items, count=len(items))

    @app.get("/v1/menus/<int:menu_id>")
    def get_menu(menu_id):
        r = db.execute("SELECT * FROM menus WHERE id=?", (menu_id,)).fetchone()
        if not r:
            return jsonify(error="menu_not_found", message="Menu tidak ditemukan"), 404
        return jsonify(_menu_row(r))

    @app.get("/v1/availability")
    def availability():
        d = _parse_date(request.args.get("date"))
        if not d:
            return jsonify(error="invalid_date", message="Parameter date wajib format YYYY-MM-DD"), 400
        if d.weekday() > 4:
            return jsonify(error="not_working_day", message="Ketring hanya melayani Senin-Jumat"), 422
        used = reserved_map(d.isoformat())
        rows = db.execute("SELECT * FROM menus WHERE active=1 ORDER BY id").fetchall()
        items = [
            {"menu_id": r["id"], "name": r["name"], "price": r["price"], "category": r["category"],
             "quota": r["daily_quota"], "available": max(r["daily_quota"] - used.get(r["id"], 0), 0)}
            for r in rows
        ]
        return jsonify(date=d.isoformat(), items=items)

    @app.post("/v1/quote")
    def quote():
        """Harga resmi + cek ketersediaan (baca saja, tidak mereservasi)."""
        body = request.get_json(silent=True) or {}
        items = body.get("items")
        if not isinstance(items, list) or not items:
            return jsonify(error="invalid_items", message="items wajib berisi minimal 1 entri"), 400
        out, problems = [], []
        cache = {}
        for it in items:
            d = _parse_date(it.get("date"))
            mid, qty = it.get("menu_id"), it.get("qty")
            if not d or not isinstance(mid, int) or not isinstance(qty, int) or qty <= 0:
                return jsonify(error="invalid_items", message="Entri item tidak valid"), 400
            m = db.execute("SELECT * FROM menus WHERE id=? AND active=1", (mid,)).fetchone()
            if not m:
                problems.append({"menu_id": mid, "date": d.isoformat(), "reason": "menu_not_found"})
                continue
            if d.isoformat() not in cache:
                cache[d.isoformat()] = reserved_map(d.isoformat())
            avail = m["daily_quota"] - cache[d.isoformat()].get(mid, 0)
            if qty > avail:
                problems.append({"menu_id": mid, "date": d.isoformat(), "reason": "insufficient_stock",
                                 "requested": qty, "available": max(avail, 0)})
            out.append({"menu_id": mid, "date": d.isoformat(), "qty": qty, "name": m["name"],
                        "unit_price": m["price"]})
        if problems:
            return jsonify(error="unavailable", message="Sebagian item tidak tersedia", problems=problems), 409
        return jsonify(items=out)

    @app.post("/v1/stock/reserve")
    def reserve():
        body = request.get_json(silent=True) or {}
        order_id, items = body.get("order_id"), body.get("items")
        if not order_id or not isinstance(items, list) or not items:
            return jsonify(error="invalid_request", message="order_id dan items wajib"), 400
        now = today().isoformat()
        db.execute("BEGIN IMMEDIATE")
        try:
            existing = db.execute(
                "SELECT status FROM reservations WHERE order_id=?", (order_id,)).fetchall()
            if existing:
                db.execute("ROLLBACK")
                if all(e["status"] == "RESERVED" for e in existing):
                    return jsonify(order_id=order_id, status="RESERVED", idempotent_replay=True), 200
                return jsonify(error="already_released", message="Reservasi sudah dilepas"), 409
            need = {}
            for it in items:
                d, mid, qty = _parse_date(it.get("date")), it.get("menu_id"), it.get("qty")
                if not d or not isinstance(mid, int) or not isinstance(qty, int) or qty <= 0:
                    db.execute("ROLLBACK")
                    return jsonify(error="invalid_items", message="Entri item tidak valid"), 400
                need[(d.isoformat(), mid)] = need.get((d.isoformat(), mid), 0) + qty
            problems = []
            for (d, mid), qty in need.items():
                m = db.execute("SELECT daily_quota FROM menus WHERE id=? AND active=1", (mid,)).fetchone()
                if not m:
                    problems.append({"menu_id": mid, "date": d, "reason": "menu_not_found"})
                    continue
                used = db.execute(
                    "SELECT COALESCE(SUM(qty),0) q FROM reservations WHERE delivery_date=? AND menu_id=? AND status='RESERVED'",
                    (d, mid)).fetchone()["q"]
                if qty > m["daily_quota"] - used:
                    problems.append({"menu_id": mid, "date": d, "reason": "insufficient_stock",
                                     "requested": qty, "available": max(m["daily_quota"] - used, 0)})
            if problems:
                db.execute("ROLLBACK")
                return jsonify(error="insufficient_stock", message="Stok tidak mencukupi", problems=problems), 409
            for (d, mid), qty in need.items():
                db.execute(
                    "INSERT INTO reservations(order_id,delivery_date,menu_id,qty,status,created_at) VALUES(?,?,?,?, 'RESERVED', ?)",
                    (order_id, d, mid, qty, now))
            db.execute("COMMIT")
        except Exception:
            db.execute("ROLLBACK")
            raise
        return jsonify(order_id=order_id, status="RESERVED", lines=len(need)), 201

    @app.post("/v1/stock/release")
    def release():
        """Compensating transaction: melepas reservasi. Idempoten."""
        body = request.get_json(silent=True) or {}
        order_id = body.get("order_id")
        if not order_id:
            return jsonify(error="invalid_request", message="order_id wajib"), 400
        cur = db.execute(
            "UPDATE reservations SET status='RELEASED' WHERE order_id=? AND status='RESERVED'", (order_id,))
        return jsonify(order_id=order_id, status="RELEASED", released_lines=cur.rowcount)

    @app.get("/v1/openapi.yaml")
    def openapi():
        path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "openapi.yaml")
        with open(path, encoding="utf-8") as f:
            return Response(f.read(), mimetype="application/yaml")

    return app
