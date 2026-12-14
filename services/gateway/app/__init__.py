"""API Gateway (BFF) Ketring Kantor: perutean, autentikasi token, dan endpoint komposit. Tanpa data bisnis."""
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from flask import Flask, Response, g, jsonify, request

from platform_kit.clock import today
from platform_kit.logging_utils import init_observability
from platform_kit.resilience import CircuitBreaker, CircuitOpenError, ServiceClient, ServiceUnavailable

from .auth import issue_token, login_required, parse_users, verify_login

SERVICES = ("catalog", "order", "payment", "notification", "recommendation")


def next_monday(d):
    return d + timedelta(days=7 - d.weekday())


def create_app(config: dict | None = None) -> Flask:
    cfg = {
        "JWT_SECRET": os.environ.get("JWT_SECRET"),
        "INTERNAL_TOKEN": os.environ.get("INTERNAL_TOKEN"),
        "USERS": parse_users(os.environ.get("GATEWAY_USERS", "")),
        "TOKEN_TTL": int(os.environ.get("TOKEN_TTL", "3600")),
        "HTTP_TIMEOUT": float(os.environ.get("HTTP_TIMEOUT", "2.0")),
        "HTTP_RETRIES": int(os.environ.get("HTTP_RETRIES", "1")),
        "BACKOFF_BASE": float(os.environ.get("BACKOFF_BASE", "0.1")),
        "BREAKER_THRESHOLD": int(os.environ.get("BREAKER_THRESHOLD", "5")),
        "BREAKER_RESET": float(os.environ.get("BREAKER_RESET", "10")),
        "ORDER_TIMEOUT": float(os.environ.get("ORDER_TIMEOUT", "15")),
        "SLEEP": time.sleep,
        "URLS": {s: os.environ.get(f"{s.upper()}_URL", f"http://{s}:5000") for s in SERVICES},
    }
    cfg.update(config or {})
    if not cfg["JWT_SECRET"]:
        raise RuntimeError("JWT_SECRET wajib diisi lewat environment (tidak ada nilai bawaan di kode)")
    app = Flask(__name__)
    app.config.update(cfg)
    app.config["MAX_CONTENT_LENGTH"] = 64 * 1024

    @app.after_request
    def add_cors_headers(response):
        origin = request.headers.get("Origin")

        if origin == "http://localhost:5173":
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
            response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization, Idempotency-Key"
            response.headers["Access-Control-Max-Age"] = "600"
            response.headers["Vary"] = "Origin"

        return response

    log = init_observability(app, "gateway")  # gateway = tepi publik, tanpa cek token internal

    clients = {
        s: ServiceClient(
            s, cfg["URLS"][s], internal_token=cfg["INTERNAL_TOKEN"], timeout=cfg["HTTP_TIMEOUT"],
            retries=cfg["HTTP_RETRIES"], backoff_base=cfg["BACKOFF_BASE"], sleep=cfg["SLEEP"],
            breaker=CircuitBreaker(s, cfg["BREAKER_THRESHOLD"], cfg["BREAKER_RESET"]))
        for s in SERVICES
    }
    app.extensions["clients"] = clients

    def ctx_headers():
        """Header konteks untuk dipakai juga di thread worker (tempat g/request tidak tersedia)."""
        return {"X-Trace-Id": g.trace_id, "X-User-Id": g.user, "X-User-Role": g.role}

    def passthrough(service, method, path, **kw):
        """Teruskan permintaan apa adanya (termasuk 4xx/5xx beserta isinya dari layanan yang hidup);
        hanya galat teknis (tidak terjangkau/timeout/circuit open) dipetakan ke 503.
        Metode selain GET tidak di-retry otomatis: bisa menimbulkan efek ganda."""
        h = ctx_headers() | kw.pop("headers", {})
        if method != "GET":
            kw.setdefault("retries", 0)
        try:
            r = clients[service].request(method, path, headers=h, raise_on_5xx=False, **kw)
        except CircuitOpenError:
            return jsonify(error=f"{service}_unavailable", message=f"Layanan {service} sedang dipulihkan (circuit open)"), 503
        except ServiceUnavailable:
            return jsonify(error=f"{service}_unavailable", message=f"Layanan {service} tidak tersedia"), 503
        return Response(r.content, status=r.status_code, mimetype=r.headers.get("Content-Type", "application/json"))

    def try_json(service, method, path, headers, **kw):
        """Panggilan untuk endpoint komposit: kembalikan (data, None) atau (None, alasan) tanpa melempar."""
        try:
            r = clients[service].request(method, path, headers=headers, **kw)
            if r.status_code >= 400:
                return None, f"{service}: status {r.status_code}"
            return r.json(), None
        except CircuitOpenError:
            return None, f"{service}: circuit open"
        except (ServiceUnavailable, ValueError) as exc:
            return None, f"{service}: {exc}"

    # ---------- auth ----------
    @app.post("/auth/login")
    def login():
        b = request.get_json(silent=True) or {}
        role = verify_login(b.get("username", ""), b.get("password", ""))
        if not role:
            return jsonify(error="invalid_credentials", message="Username atau password salah"), 401
        return jsonify(access_token=issue_token(b["username"], role), token_type="Bearer",
                       expires_in=cfg["TOKEN_TTL"], role=role)

    # ---------- proxy sederhana ----------
    @app.get("/api/v1/menus")
    @login_required()
    def menus():
        return passthrough("catalog", "GET", "/v1/menus", params=request.args)

    @app.get("/api/v1/availability")
    @login_required()
    def availability():
        return passthrough("catalog", "GET", "/v1/availability", params=request.args)

    @app.post("/api/v1/orders")
    @login_required()
    def create_order():
        extra = {"Idempotency-Key": request.headers["Idempotency-Key"]} if "Idempotency-Key" in request.headers else {}
        # Saga memanggil beberapa layanan berurutan -> timeout lebih longgar dari panggilan biasa
        return passthrough("order", "POST", "/v1/orders", json=request.get_json(silent=True) or {}, headers=extra,
                           timeout=cfg["ORDER_TIMEOUT"])

    @app.get("/api/v1/orders")
    @login_required()
    def list_orders():
        return passthrough("order", "GET", "/v1/orders")

    @app.get("/api/v1/orders/<order_id>")
    @login_required()
    def get_order(order_id):
        return passthrough("order", "GET", f"/v1/orders/{order_id}")

    @app.post("/api/v1/orders/<order_id>/cancel")
    @login_required()
    def cancel_order(order_id):
        return passthrough("order", "POST", f"/v1/orders/{order_id}/cancel", timeout=cfg["ORDER_TIMEOUT"])

    @app.get("/api/v1/schedule")
    @login_required()
    def schedule():
        return passthrough("order", "GET", "/v1/schedule", params=request.args)

    @app.get("/api/v1/notifications")
    @login_required()
    def notifications():
        return passthrough("notification", "GET", "/v1/notifications", params={"user_id": g.user})

    @app.get("/api/v1/admin/kitchen")
    @login_required(roles={"admin"})
    def kitchen():
        return passthrough("order", "GET", "/v1/kitchen/daily", params=request.args)

    # ---------- endpoint komposit ----------
    def history_ids(headers):
        data, err = try_json("order", "GET", "/v1/orders", headers)
        if err:
            return [], err
        ids = []
        for o in reversed(data.get("items", [])):  # terlama -> terbaru
            if o["status"] == "CONFIRMED":
                ids += [ln["menu_id"] for ln in o["lines"]]
        return ids[-30:], None

    @app.get("/api/v1/dashboard")
    @login_required()
    def dashboard():
        """Satu respons: jadwal 5 hari kerja + rekomendasi menu + notifikasi terbaru.
        Bagian yang gagal dilaporkan di `degraded`, bukan menggagalkan seluruh respons."""
        ws = request.args.get("week_start") or next_monday(today()).isoformat()
        h = ctx_headers()
        with ThreadPoolExecutor(max_workers=4) as ex:
            f_sched = ex.submit(try_json, "order", "GET", "/v1/schedule", h, params={"week_start": ws})
            f_notif = ex.submit(try_json, "notification", "GET", "/v1/notifications", h, params={"user_id": g.user})
            f_menu = ex.submit(try_json, "catalog", "GET", "/v1/menus", h)
            f_hist = ex.submit(history_ids, h)
            sched, e1 = f_sched.result()
            notif, e2 = f_notif.result()
            menus_, e3 = f_menu.result()
            (hist, _e4) = f_hist.result()
        recs, e5 = None, None
        if menus_:
            cands = [{"id": m["id"], "name": m["name"], "category": m["category"], "price": m["price"], "tags": m["tags"]}
                     for m in menus_["items"]]
            recs, e5 = try_json("recommendation", "POST", "/v1/recommendations/menu", h,
                                json={"candidates": cands, "history": hist, "limit": 3})
        degraded = {name: err for name, err in (("schedule", e1), ("notifications", e2), ("menus", e3),
                                                ("recommendation", e5)) if err}
        return jsonify(
            user=g.user, week_start=ws,
            schedule=sched, notifications=(notif or {}).get("items", [])[:5] if notif else None,
            recommendations=recs["items"] if recs else None,
            recommendation_info={"model": recs["model"]["version"], "cold_start": recs["cold_start"]} if recs else None,
            menu_count=menus_["count"] if menus_ else None,
            degraded=degraded)

    @app.get("/api/v1/weekly-plan/suggest")
    @login_required()
    def weekly_plan():
        """Saran menu Senin-Jumat: menu (Katalog) + riwayat (Pesanan) + rencana (AI) + sisa kuota per hari (Katalog)."""
        ws_s = request.args.get("week_start") or next_monday(today()).isoformat()
        try:
            from datetime import date
            ws = date.fromisoformat(ws_s)
        except ValueError:
            return jsonify(error="invalid_date", message="week_start harus YYYY-MM-DD"), 400
        if ws.weekday() != 0:
            return jsonify(error="invalid_date", message="week_start harus hari Senin"), 400
        h = ctx_headers()
        menus_, err = try_json("catalog", "GET", "/v1/menus", h)
        if err:
            return jsonify(error="catalog_unavailable", message="Daftar menu tidak tersedia", detail=err), 503
        prefs = {}
        if request.args.get("vegetarian") in ("1", "true"):
            prefs["require_tags"] = ["vegetarian"]
        if request.args.get("exclude_tags"):
            prefs["exclude_tags"] = request.args["exclude_tags"].split(",")
        cands = [{"id": m["id"], "name": m["name"], "category": m["category"], "price": m["price"], "tags": m["tags"]}
                 for m in menus_["items"]]
        days = [(ws + timedelta(days=i)).isoformat() for i in range(5)]
        with ThreadPoolExecutor(max_workers=6) as ex:
            f_hist = ex.submit(history_ids, h)
            f_av = [ex.submit(try_json, "catalog", "GET", "/v1/availability", h, params={"date": d}) for d in days]
            hist, _ = f_hist.result()
            avail = [f.result() for f in f_av]
        ai, ai_err = try_json("recommendation", "POST", "/v1/recommendations/weekly-plan", h,
                              json={"candidates": cands, "history": hist, "preferences": prefs})
        degraded = {}
        if ai:
            plan, source = ai["plan"], f"ai:{ai['model']['version']}"
        else:  # fallback deterministik: rotasi menu sesuai prefensi, tetap berguna saat AI mati
            degraded["recommendation"] = ai_err
            pool = [c for c in cands if not (set(prefs.get("exclude_tags", [])) & set(c["tags"]))
                    and set(prefs.get("require_tags", [])) <= set(c["tags"])]
            if not pool:
                return jsonify(error="no_candidates", message="Tidak ada menu yang cocok dengan preferensi"), 422
            plan = [{"weekday": n, "menu_id": pool[i % len(pool)]["id"], "name": pool[i % len(pool)]["name"],
                     "category": pool[i % len(pool)]["category"], "reason": "rotasi menu (fallback)"}
                    for i, n in enumerate(["Senin", "Selasa", "Rabu", "Kamis", "Jumat"])]
            source = "fallback-rotation"
        out = []
        for i, p in enumerate(plan):
            data, aerr = avail[i]
            left = None
            if data:
                left = next((x["available"] for x in data["items"] if x["menu_id"] == p["menu_id"]), None)
            else:
                degraded.setdefault("availability", aerr)
            out.append({"date": days[i], **p, "remaining_quota": left})
        return jsonify(week_start=ws.isoformat(), source=source, days=out, degraded=degraded)

    # ---------- readiness & kontrak ----------
    @app.get("/ready")
    def ready():
        status = {}
        for s, c in clients.items():
            try:
                r = c.session.get(f"{c.base_url}/health", timeout=1.0)
                status[s] = "ok" if r.status_code == 200 else f"status {r.status_code}"
            except Exception as exc:  # noqa: BLE001
                status[s] = f"down: {type(exc).__name__}"
        status["breakers"] = {s: c.breaker.state for s, c in clients.items()}
        return jsonify(status), (200 if all(v == "ok" for k, v in status.items() if k != "breakers") else 503)

    @app.get("/api/v1/openapi.yaml")
    def openapi():
        path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "openapi.yaml")
        with open(path, encoding="utf-8") as f:
            return Response(f.read(), mimetype="application/yaml")

    log.info("gateway siap")
    return app
