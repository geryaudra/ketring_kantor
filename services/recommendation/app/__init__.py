"""Layanan Rekomendasi AI: rekomendasi menu dan rencana menu 5 hari kerja. Stateless, tanpa data pengguna."""
import json
import os

from flask import Flask, Response, jsonify, request

from platform_kit.logging_utils import init_observability

from .model import LIMITATIONS, Recommender


def _clean_candidates(raw, exclude_tags=(), require_tags=(), max_price=None):
    out = []
    for c in raw or []:
        if not isinstance(c, dict) or not isinstance(c.get("id"), int):
            continue
        tags = set(c.get("tags") or [])
        if tags & set(exclude_tags):
            continue
        if require_tags and not set(require_tags) <= tags:
            continue
        if max_price is not None and c.get("price") is not None and c["price"] > max_price:
            continue
        out.append(c)
    return out


def create_app(config: dict | None = None) -> Flask:
    cfg = {
        "MODEL_PATH": os.environ.get("MODEL_PATH", os.path.join(os.path.dirname(os.path.dirname(__file__)), "models", "recommender-v1.json")),
        "INTERNAL_TOKEN": os.environ.get("INTERNAL_TOKEN"),
    }
    cfg.update(config or {})
    app = Flask(__name__)
    log = init_observability(app, "recommendation", cfg["INTERNAL_TOKEN"])
    rec = None
    try:
        with open(cfg["MODEL_PATH"], encoding="utf-8") as f:
            rec = Recommender(json.load(f))
        log.info(f"model dimuat: {rec.meta['version']}")
    except (OSError, ValueError, KeyError) as exc:
        log.error(f"model gagal dimuat: {exc}")
    app.extensions["recommender"] = rec

    def need_model():
        if rec is None:
            return jsonify(error="model_unavailable", message="Model belum termuat"), 503
        return None

    def parse(body):
        history = [h for h in (body.get("history") or []) if isinstance(h, int)]
        prefs = body.get("preferences") or {}
        cands = _clean_candidates(body.get("candidates"), prefs.get("exclude_tags") or (),
                                  prefs.get("require_tags") or (), prefs.get("max_price"))
        return history, cands

    @app.get("/v1/model")
    def model_info():
        if (e := need_model()):
            return e
        return jsonify(model=rec.meta, limitations=LIMITATIONS)

    @app.post("/v1/recommendations/menu")
    def recommend_menu():
        if (e := need_model()):
            return e
        body = request.get_json(silent=True) or {}
        history, cands = parse(body)
        if not cands:
            return jsonify(error="no_candidates", message="candidates kosong setelah penyaringan"), 422
        limit = min(max(int(body.get("limit", 5)), 1), 20)
        return jsonify(items=rec.rank(cands, history, limit), cold_start=not history,
                       model=rec.meta, limitations=LIMITATIONS)

    @app.post("/v1/recommendations/weekly-plan")
    def weekly_plan():
        if (e := need_model()):
            return e
        body = request.get_json(silent=True) or {}
        history, cands = parse(body)
        if not cands:
            return jsonify(error="no_candidates", message="candidates kosong setelah penyaringan"), 422
        return jsonify(plan=rec.weekly_plan(cands, history, 5), cold_start=not history,
                       model=rec.meta, limitations=LIMITATIONS)

    @app.get("/v1/openapi.yaml")
    def openapi():
        path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "openapi.yaml")
        with open(path, encoding="utf-8") as f:
            return Response(f.read(), mimetype="application/yaml")

    return app
