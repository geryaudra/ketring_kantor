from pathlib import Path

import pytest
import requests
import responses
import yaml

from platform_kit.events import InMemoryBus

CAT, PAY = "http://catalog:5000", "http://payment:5000"
WEEK = ["2030-01-07", "2030-01-08", "2030-01-09", "2030-01-10", "2030-01-11"]
H = {"X-User-Id": "budi", "X-User-Role": "employee"}


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_FAKE_TODAY", "2030-01-02")  # Rabu
    from app import create_app

    bus = InMemoryBus()
    app = create_app({
        "DB_PATH": str(tmp_path / "o.db"), "INTERNAL_TOKEN": "tok", "BUS": bus, "START_RELAY": False,
        "SLEEP": lambda s: None, "BACKOFF_BASE": 0, "CATALOG_URL": CAT, "PAYMENT_URL": PAY})
    c = app.test_client()
    c.environ_base["HTTP_X_INTERNAL_TOKEN"] = "tok"
    return c, bus, app


def lines(days=WEEK, menu=1, slot="12:00-12:30"):
    return [{"date": d, "menu_id": menu, "qty": 1, "time_slot": slot} for d in days]


def body(days=WEEK, method="qris", **kw):
    return {"company_name": "PT Contoh", "delivery_address": "Gedung A Lt 3", "payment_method": method,
            "lines": lines(days)} | kw


def mock_catalog_ok(rsps, price=28000):
    def quote(request):
        import json
        items = json.loads(request.body)["items"]
        out = [{"menu_id": i["menu_id"], "date": i["date"], "qty": i["qty"], "name": "Nasi Ayam Bakar Madu",
                "unit_price": price} for i in items]
        return 200, {}, json.dumps({"items": out})
    rsps.add_callback(responses.POST, f"{CAT}/v1/quote", callback=quote, content_type="application/json")
    rsps.add(responses.POST, f"{CAT}/v1/stock/reserve", json={"status": "RESERVED"}, status=201)
    rsps.add(responses.POST, f"{CAT}/v1/stock/release", json={"status": "RELEASED"}, status=200)


def calls(rsps, suffix):
    return [c for c in rsps.calls if c.request.url.endswith(suffix)]


def test_validasi_aturan_hari_kerja_dan_minggu(env):
    c, _, _ = env
    r = c.post("/v1/orders", json=body(["2030-01-12"]), headers=H)  # Sabtu
    assert r.status_code == 422 and any("bukan hari kerja" in e for e in r.get_json()["details"])
    r = c.post("/v1/orders", json=body(["2030-01-07", "2030-01-14"]), headers=H)  # dua minggu
    assert any("minggu yang sama" in e for e in r.get_json()["details"])
    r = c.post("/v1/orders", json=body(["2030-01-02"]), headers=H)  # hari ini (< H-1)
    assert any("batas pemesanan" in e for e in r.get_json()["details"])
    bad = body()
    bad["lines"][0]["time_slot"] = "03:00-04:00"
    assert c.post("/v1/orders", json=bad, headers=H).status_code == 422
    dup = body(["2030-01-07", "2030-01-07"])
    assert any("duplikat" in e for e in c.post("/v1/orders", json=dup, headers=H).get_json()["details"])
    assert c.post("/v1/orders", json=body(), headers={}).status_code == 400  # tanpa user


@responses.activate
def test_saga_sukses_paket_5_hari_diskon_dan_event(env):
    c, bus, _ = env
    mock_catalog_ok(responses)
    responses.add(responses.POST, f"{PAY}/v1/payments", json={"status": "PAID"}, status=201)
    r = c.post("/v1/orders", json=body(), headers=H)
    o = r.get_json()
    assert r.status_code == 201 and o["status"] == "CONFIRMED"
    assert o["full_week"] and o["subtotal"] == 140000 and o["discount"] == 7000 and o["total_amount"] == 133000
    assert [s["step"] for s in o["saga"]] == ["create_order", "reserve_stock", "charge_payment", "confirm_order"]
    ev = bus.published
    assert [e["type"] for e in ev] == ["order.confirmed"]
    assert len(ev[0]["data"]["lines"]) == 5 and ev[0]["version"] == 1


@responses.activate
def test_paket_parsial_tanpa_diskon(env):
    c, _, _ = env
    mock_catalog_ok(responses)
    responses.add(responses.POST, f"{PAY}/v1/payments", json={"status": "PAID"}, status=201)
    o = c.post("/v1/orders", json=body(WEEK[:3]), headers=H).get_json()
    assert not o["full_week"] and o["discount"] == 0 and o["total_amount"] == 84000


@responses.activate
def test_pembayaran_gagal_memicu_kompensasi_stok(env):
    c, bus, _ = env
    mock_catalog_ok(responses)
    responses.add(responses.POST, f"{PAY}/v1/payments", json={"failure_reason": "DECLINED"}, status=402)
    r = c.post("/v1/orders", json=body(method="simulate_fail"), headers=H)
    o = r.get_json()
    assert r.status_code == 402 and o["status"] == "CANCELLED" and o["failure_reason"] == "PAYMENT_FAILED"
    assert len(calls(responses, "/v1/stock/release")) == 1  # compensating transaction berjalan
    assert not calls(responses, "/refund")  # belum ada uang yang perlu dikembalikan
    assert [e["type"] for e in bus.published] == ["payment.failed", "order.cancelled"]


@responses.activate
def test_stok_habis_saat_reservasi_tidak_memanggil_pembayaran(env):
    c, bus, _ = env
    mock_catalog_ok(responses)
    responses.replace(responses.POST, f"{CAT}/v1/stock/reserve", json={"error": "insufficient_stock"}, status=409)
    r = c.post("/v1/orders", json=body(), headers=H)
    assert r.status_code == 409 and r.get_json()["status"] == "REJECTED"
    assert not calls(responses, "/v1/payments")
    assert bus.published[0]["type"] == "order.rejected"


@responses.activate
def test_quote_menolak_tidak_menyimpan_pesanan(env):
    c, _, _ = env
    responses.add(responses.POST, f"{CAT}/v1/quote", json={"problems": []}, status=409)
    assert c.post("/v1/orders", json=body(), headers=H).status_code == 409
    assert c.get("/v1/orders", headers=H).get_json()["items"] == []


@responses.activate
def test_katalog_mati_saat_quote_503_dengan_retry(env):
    c, _, _ = env
    responses.add(responses.POST, f"{CAT}/v1/quote", body=requests.ConnectionError("down"))
    r = c.post("/v1/orders", json=body(), headers=H)
    assert r.status_code == 503 and r.get_json()["error"] == "catalog_unavailable"
    assert len(calls(responses, "/v1/quote")) == 3  # 1 percobaan + 2 retry
    assert c.get("/v1/orders", headers=H).get_json()["items"] == []


@responses.activate
def test_timeout_pembayaran_dikompensasi_refund_dan_release(env):
    c, _, _ = env
    mock_catalog_ok(responses)
    responses.add(responses.POST, f"{PAY}/v1/payments", body=requests.Timeout("lambat"))
    import re
    responses.add(responses.POST, re.compile(rf"{PAY}/v1/payments/.+/refund"), json={"status": "NOT_REFUNDABLE"}, status=200)
    r = c.post("/v1/orders", json=body(), headers=H)
    assert r.status_code == 503 and r.get_json()["status"] == "CANCELLED"
    assert len(calls(responses, "/v1/stock/release")) == 1 and len(calls(responses, "/refund")) == 1


@responses.activate
def test_kompensasi_gagal_menjadi_pending_lalu_direkonsiliasi(env):
    c, _, app = env
    mock_catalog_ok(responses)
    responses.replace(responses.POST, f"{CAT}/v1/stock/release", body=requests.ConnectionError("down"))
    responses.add(responses.POST, f"{PAY}/v1/payments", json={"failure_reason": "DECLINED"}, status=402)
    o = c.post("/v1/orders", json=body(), headers=H).get_json()
    assert o["status"] == "COMPENSATION_PENDING"
    responses.replace(responses.POST, f"{CAT}/v1/stock/release", json={"status": "RELEASED"}, status=200)
    assert app.extensions["reconcile"]() == 1
    assert c.get(f"/v1/orders/{o['id']}", headers=H).get_json()["status"] == "CANCELLED"


@responses.activate
def test_idempotency_key_mencegah_pesanan_dan_tagihan_ganda(env):
    c, _, _ = env
    mock_catalog_ok(responses)
    responses.add(responses.POST, f"{PAY}/v1/payments", json={"status": "PAID"}, status=201)
    h = H | {"Idempotency-Key": "abc-1"}
    a = c.post("/v1/orders", json=body(), headers=h).get_json()
    b = c.post("/v1/orders", json=body(), headers=h)
    assert b.status_code == 200 and b.get_json()["id"] == a["id"]
    assert len(calls(responses, "/v1/payments")) == 1


@responses.activate
def test_pembatalan_refund_dan_batas_waktu(env, monkeypatch):
    c, bus, _ = env
    mock_catalog_ok(responses)
    responses.add(responses.POST, f"{PAY}/v1/payments", json={"status": "PAID"}, status=201)
    import re
    responses.add(responses.POST, re.compile(rf"{PAY}/v1/payments/.+/refund"), json={"status": "REFUNDED"}, status=200)
    o = c.post("/v1/orders", json=body(), headers=H).get_json()
    assert c.post(f"/v1/orders/{o['id']}/cancel", headers={"X-User-Id": "orang-lain"}).status_code == 404
    r = c.post(f"/v1/orders/{o['id']}/cancel", headers=H)
    assert r.status_code == 200 and r.get_json()["status"] == "CANCELLED"
    assert "order.cancelled" in [e["type"] for e in bus.published]
    assert c.post(f"/v1/orders/{o['id']}/cancel", headers=H).status_code == 409  # sudah dibatalkan
    # jendela pembatalan tertutup: sehari sebelum pengantaran pertama sudah lewat
    o2 = c.post("/v1/orders", json=body(), headers=H).get_json()
    monkeypatch.setenv("APP_FAKE_TODAY", "2030-01-07")
    assert c.post(f"/v1/orders/{o2['id']}/cancel", headers=H).get_json()["error"] == "cancel_window_closed"


@responses.activate
def test_jadwal_mingguan_dan_rekap_dapur(env):
    c, _, _ = env
    mock_catalog_ok(responses)
    responses.add(responses.POST, f"{PAY}/v1/payments", json={"status": "PAID"}, status=201)
    c.post("/v1/orders", json=body(WEEK[:2]), headers=H)
    s = c.get("/v1/schedule?week_start=2030-01-07", headers=H).get_json()
    assert [len(d["deliveries"]) for d in s["days"]] == [1, 1, 0, 0, 0] and s["days_covered"] == 2
    assert s["days"][0]["weekday"] == "Senin"
    assert c.get("/v1/kitchen/daily?date=2030-01-07", headers=H).status_code == 403
    k = c.get("/v1/kitchen/daily?date=2030-01-07", headers=H | {"X-User-Role": "admin"}).get_json()
    assert k["total_portions"] == 1 and k["per_slot"][0]["time_slot"] == "12:00-12:30"


@responses.activate
def test_outbox_menahan_event_saat_broker_mati(env):
    c, bus, app = env
    mock_catalog_ok(responses)
    responses.add(responses.POST, f"{PAY}/v1/payments", json={"status": "PAID"}, status=201)
    orig = bus.publish
    bus.publish = lambda e: (_ for _ in ()).throw(RuntimeError("broker mati"))
    r = c.post("/v1/orders", json=body(), headers=H)
    assert r.status_code == 201  # pesanan tetap berhasil walau broker mati
    assert bus.published == []
    bus.publish = orig
    assert app.extensions["flush_outbox"]() == 1 and len(bus.published) == 1


def test_kontrak_openapi_sesuai_rute(env):
    c, _, app = env
    spec = yaml.safe_load((Path(__file__).resolve().parents[1] / "openapi.yaml").read_text())
    routes = {r.rule.replace("<order_id>", "{order_id}") for r in app.url_map.iter_rules()}
    for p in spec["paths"]:
        assert p in routes
