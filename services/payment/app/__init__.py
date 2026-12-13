"""Layanan Pembayaran (SIMULASI, tidak memproses uang sungguhan)."""
import os
import random

from flask import Flask, Response, jsonify, request

from platform_kit.clock import today
from platform_kit.db import connect
from platform_kit.logging_utils import init_observability

METHODS = {"qris", "virtual_account", "credit_card", "simulate_fail"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS payments(
  order_id TEXT PRIMARY KEY, user_id TEXT, amount INTEGER NOT NULL, method TEXT NOT NULL,
  status TEXT NOT NULL, failure_reason TEXT, refund_amount INTEGER DEFAULT 0,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
"""


def _row(r):
    return {k: r[k] for k in r.keys()}


def create_app(config: dict | None = None) -> Flask:
    cfg = {
        "DB_PATH": os.environ.get("PAYMENT_DB_PATH", "payment.db"),
        "INTERNAL_TOKEN": os.environ.get("INTERNAL_TOKEN"),
        "LIMIT": int(os.environ.get("PAYMENT_LIMIT", "5000000")),
        "FAIL_RATE": float(os.environ.get("PAYMENT_FAIL_RATE", "0")),  # untuk eksperimen chaos
    }
    cfg.update(config or {})
    app = Flask(__name__)
    app.config.update(cfg)
    log = init_observability(app, "payment", cfg["INTERNAL_TOKEN"])
    db = connect(cfg["DB_PATH"])
    db.executescript(SCHEMA)

    @app.post("/v1/payments")
    def charge():
        b = request.get_json(silent=True) or {}
        order_id, amount, method = b.get("order_id"), b.get("amount"), b.get("method")
        if not order_id or not isinstance(amount, int) or amount <= 0 or method not in METHODS:
            return jsonify(error="invalid_request",
                           message=f"order_id, amount (int>0), method {sorted(METHODS)} wajib"), 400
        ex = db.execute("SELECT * FROM payments WHERE order_id=?", (order_id,)).fetchone()
        if ex:  # idempoten: pemanggilan ulang tidak menagih dua kali
            code = 402 if ex["status"] == "FAILED" else 200
            return jsonify(_row(ex) | {"idempotent_replay": True}), code
        now = today().isoformat()
        reason = None
        if method == "simulate_fail":
            reason = "DECLINED"
        elif amount > cfg["LIMIT"]:
            reason = "LIMIT_EXCEEDED"
        elif cfg["FAIL_RATE"] and random.random() < cfg["FAIL_RATE"]:
            reason = "RANDOM_FAILURE"
        status = "FAILED" if reason else "PAID"
        db.execute(
            "INSERT INTO payments(order_id,user_id,amount,method,status,failure_reason,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (order_id, b.get("user_id"), amount, method, status, reason, now, now))
        row = db.execute("SELECT * FROM payments WHERE order_id=?", (order_id,)).fetchone()
        log.info(f"payment {status}", extra={"fields": {"order_id": order_id, "amount": amount}})
        return jsonify(_row(row)), (402 if reason else 201)

    @app.get("/v1/payments/<order_id>")
    def get_payment(order_id):
        r = db.execute("SELECT * FROM payments WHERE order_id=?", (order_id,)).fetchone()
        if not r:
            return jsonify(error="payment_not_found", message="Pembayaran tidak ditemukan"), 404
        return jsonify(_row(r))

    @app.post("/v1/payments/<order_id>/refund")
    def refund(order_id):
        """Compensating transaction. Idempoten; tanpa pembayaran PAID berarti no-op."""
        r = db.execute("SELECT * FROM payments WHERE order_id=?", (order_id,)).fetchone()
        if not r or r["status"] == "FAILED":
            return jsonify(order_id=order_id, status="NOT_REFUNDABLE", refund_amount=0), 200
        if r["status"] == "REFUNDED":
            return jsonify(order_id=order_id, status="REFUNDED", refund_amount=r["refund_amount"],
                           idempotent_replay=True)
        db.execute("UPDATE payments SET status='REFUNDED', refund_amount=amount, updated_at=? WHERE order_id=?",
                   (today().isoformat(), order_id))
        return jsonify(order_id=order_id, status="REFUNDED", refund_amount=r["amount"])

    @app.get("/v1/openapi.yaml")
    def openapi():
        path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "openapi.yaml")
        with open(path, encoding="utf-8") as f:
            return Response(f.read(), mimetype="application/yaml")

    return app
