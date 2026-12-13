import re
import time
from pathlib import Path

import jwt
import pytest
import requests
import responses
import yaml

from app.auth import hash_password

URL = {s: f"http://{s}:5000" for s in ("catalog", "order", "payment", "notification", "recommendation")}
SECRET = "secret-tes"
SALT = "abc123"
USERS = (f"budi:employee:{SALT}:{hash_password('pw-budi', SALT)};"
         f"admin:admin:{SALT}:{hash_password('pw-admin', SALT)}")


@pytest.fixture()
def client():
    from app import create_app
    app = create_app({"JWT_SECRET": SECRET, "INTERNAL_TOKEN": "tok", "URLS": URL, "SLEEP": lambda s: None,
                      "BACKOFF_BASE": 0, "HTTP_RETRIES": 1, "BREAKER_THRESHOLD": 3, "BREAKER_RESET": 60,
                      "USERS": __import__("app.auth", fromlist=["x"]).parse_users(USERS)})
    return app.test_client()


def login(c, user="budi", pw="pw-budi"):
    r = c.post("/auth/login", json={"username": user, "password": pw})
    return r


def auth(c, user="budi", pw="pw-budi"):
    return {"Authorization": f"Bearer {login(c, user, pw).get_json()['access_token']}"}


def test_tidak_boleh_start_tanpa_jwt_secret(monkeypatch):
    from app import create_app
    monkeypatch.delenv("JWT_SECRET", raising=False)
    with pytest.raises(RuntimeError):
        create_app({"JWT_SECRET": None})


def test_login_sukses_dan_gagal(client):
    assert login(client).status_code == 200
    assert login(client, pw="salah").status_code == 401
    assert login(client, user="hantu").status_code == 401


def test_endpoint_dilindungi_token(client):
    assert client.get("/api/v1/menus").status_code == 401
    assert client.get("/api/v1/menus", headers={"Authorization": "Bearer ngawur"}).status_code == 401
    expired = jwt.encode({"sub": "budi", "role": "employee", "exp": int(time.time()) - 10}, SECRET, algorithm="HS256")
    r = client.get("/api/v1/menus", headers={"Authorization": f"Bearer {expired}"})
    assert r.status_code == 401 and r.get_json()["error"] == "token_expired"
    forged = jwt.encode({"sub": "budi", "role": "admin", "exp": int(time.time()) + 99}, "kunci-lain", algorithm="HS256")
    assert client.get("/api/v1/menus", headers={"Authorization": f"Bearer {forged}"}).status_code == 401


def test_admin_only(client):
    assert client.get("/api/v1/admin/kitchen?date=2030-01-07", headers=auth(client)).status_code == 403


@responses.activate
def test_identitas_dari_token_bukan_dari_klien_dan_trace_id_diteruskan(client):
    responses.add(responses.POST, f"{URL['order']}/v1/orders", json={"id": "x"}, status=201)
    h = auth(client) | {"X-User-Id": "penyusup", "X-Trace-Id": "trace-123", "Idempotency-Key": "k1"}
    r = client.post("/api/v1/orders", json={"lines": []}, headers=h)
    sent = responses.calls[0].request.headers
    assert r.status_code == 201
    assert sent["X-User-Id"] == "budi" and sent["X-Trace-Id"] == "trace-123"  # X-User-Id palsu diabaikan
    assert sent["X-Internal-Token"] == "tok" and sent["Idempotency-Key"] == "k1"
    assert r.headers["X-Trace-Id"] == "trace-123"


def mock_dashboard(rsps, ai_ok=True):
    rsps.add(responses.GET, f"{URL['order']}/v1/schedule", json={"days": [], "days_covered": 0})
    rsps.add(responses.GET, f"{URL['order']}/v1/orders", json={"items": [
        {"status": "CONFIRMED", "lines": [{"menu_id": 7}, {"menu_id": 8}]}]})
    rsps.add(responses.GET, f"{URL['notification']}/v1/notifications", json={"items": [{"message": "halo"}]})
    rsps.add(responses.GET, f"{URL['catalog']}/v1/menus", json={"count": 2, "items": [
        {"id": 7, "name": "Gado", "category": "sayur", "price": 22000, "tags": ["vegetarian"]},
        {"id": 8, "name": "Tahu", "category": "sayur", "price": 21000, "tags": ["vegetarian"]}]})
    if ai_ok:
        rsps.add(responses.POST, f"{URL['recommendation']}/v1/recommendations/menu", json={
            "items": [{"menu_id": 7, "score": 0.9}], "cold_start": False, "model": {"version": "v1"}})
    else:
        rsps.add(responses.POST, f"{URL['recommendation']}/v1/recommendations/menu", body=requests.ConnectionError("down"))


@responses.activate
def test_dashboard_komposit_menggabungkan_tiga_layanan(client):
    mock_dashboard(responses)
    r = client.get("/api/v1/dashboard?week_start=2030-01-07", headers=auth(client)).get_json()
    assert r["schedule"]["days_covered"] == 0 and r["notifications"][0]["message"] == "halo"
    assert r["recommendations"][0]["menu_id"] == 7 and r["degraded"] == {}
    ai_call = [c for c in responses.calls if "recommendations" in c.request.url][0]
    assert b'"history": [7, 8]' in ai_call.request.body  # riwayat milik pengguna diteruskan ke AI


@responses.activate
def test_dashboard_degradasi_saat_ai_mati_tetap_200(client):
    mock_dashboard(responses, ai_ok=False)
    r = client.get("/api/v1/dashboard?week_start=2030-01-07", headers=auth(client))
    body = r.get_json()
    assert r.status_code == 200 and body["recommendations"] is None
    assert "recommendation" in body["degraded"] and body["schedule"] is not None


@responses.activate
def test_circuit_breaker_membuka_dan_gagal_cepat(client):
    mock_dashboard(responses, ai_ok=False)
    h = auth(client)
    for _ in range(3):
        client.get("/api/v1/dashboard?week_start=2030-01-07", headers=h)
    n_before = len([c for c in responses.calls if "recommendations" in c.request.url])
    r = client.get("/api/v1/dashboard?week_start=2030-01-07", headers=h).get_json()
    n_after = len([c for c in responses.calls if "recommendations" in c.request.url])
    assert n_after == n_before  # sirkuit terbuka: tidak lagi memukul layanan yang mati
    assert "circuit open" in r["degraded"]["recommendation"]
    assert client.application.extensions["clients"]["recommendation"].breaker.state == "open"


@responses.activate
def test_proxy_503_bila_layanan_mati(client):
    responses.add(responses.GET, f"{URL['catalog']}/v1/menus", body=requests.ConnectionError("down"))
    r = client.get("/api/v1/menus", headers=auth(client))
    assert r.status_code == 503 and r.get_json()["error"] == "catalog_unavailable"


def mock_plan(rsps, ai):
    rsps.add(responses.GET, f"{URL['catalog']}/v1/menus", json={"count": 3, "items": [
        {"id": i, "name": f"M{i}", "category": "c", "price": 20000, "tags": ["vegetarian"] if i > 1 else []} for i in (1, 2, 3)]})
    rsps.add(responses.GET, f"{URL['order']}/v1/orders", json={"items": []})
    rsps.add(responses.GET, re.compile(rf"{URL['catalog']}/v1/availability.*"),
             json={"items": [{"menu_id": i, "available": 10 + i} for i in (1, 2, 3)]})
    if ai:
        plan = [{"weekday": n, "menu_id": 2, "name": "M2", "category": "c"} for n in ("Senin", "Selasa", "Rabu", "Kamis", "Jumat")]
        rsps.add(responses.POST, f"{URL['recommendation']}/v1/recommendations/weekly-plan",
                 json={"plan": plan, "model": {"version": "v1"}})
    else:
        rsps.add(responses.POST, f"{URL['recommendation']}/v1/recommendations/weekly-plan", body=requests.Timeout("lambat"))


@responses.activate
def test_saran_menu_mingguan_dengan_ai(client):
    mock_plan(responses, ai=True)
    r = client.get("/api/v1/weekly-plan/suggest?week_start=2030-01-07", headers=auth(client)).get_json()
    assert r["source"] == "ai:v1" and len(r["days"]) == 5 and r["days"][0]["remaining_quota"] == 12
    assert [d["date"] for d in r["days"]] == ["2030-01-07", "2030-01-08", "2030-01-09", "2030-01-10", "2030-01-11"]


@responses.activate
def test_saran_menu_fallback_saat_ai_mati_dan_filter_vegetarian(client):
    mock_plan(responses, ai=False)
    r = client.get("/api/v1/weekly-plan/suggest?week_start=2030-01-07&vegetarian=true", headers=auth(client)).get_json()
    assert r["source"] == "fallback-rotation" and "recommendation" in r["degraded"]
    assert all(d["menu_id"] in (2, 3) for d in r["days"])  # menu 1 bukan vegetarian


def test_saran_menu_validasi_tanggal(client):
    assert client.get("/api/v1/weekly-plan/suggest?week_start=2030-01-08", headers=auth(client)).status_code == 400


def test_kontrak_openapi_sesuai_rute(client):
    spec = yaml.safe_load((Path(__file__).resolve().parents[1] / "openapi.yaml").read_text())
    routes = {r.rule.replace("<order_id>", "{order_id}") for r in client.application.url_map.iter_rules()}
    assert set(spec["paths"]) <= routes


@responses.activate
def test_post_pesanan_tidak_di_retry_dan_isi_503_diteruskan(client):
    """Regresi: gateway pernah me-retry POST /orders (risiko pesanan ganda) dan membuang isi respons 503."""
    responses.add(responses.POST, f"{URL['order']}/v1/orders",
                  json={"status": "CANCELLED", "error": "payment_unavailable"}, status=503)
    r = client.post("/api/v1/orders", json={"lines": []}, headers=auth(client))
    assert r.status_code == 503 and r.get_json()["status"] == "CANCELLED"
    assert len(responses.calls) == 1  # tepat satu kali, tanpa retry


@responses.activate
def test_post_pesanan_timeout_tidak_di_retry(client):
    responses.add(responses.POST, f"{URL['order']}/v1/orders", body=requests.Timeout("lambat"))
    r = client.post("/api/v1/orders", json={"lines": []}, headers=auth(client))
    assert r.status_code == 503 and len(responses.calls) == 1
