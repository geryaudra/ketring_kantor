from pathlib import Path

import yaml


def pay(client, oid="o1", amount=100000, method="qris"):
    return client.post("/v1/payments", json={"order_id": oid, "amount": amount, "method": method})


def test_bayar_sukses(client):
    r = pay(client)
    assert r.status_code == 201 and r.get_json()["status"] == "PAID"


def test_bayar_idempoten_tidak_menagih_dua_kali(client):
    pay(client)
    r = pay(client)
    assert r.status_code == 200 and r.get_json()["idempotent_replay"]


def test_gagal_simulasi_402(client):
    r = pay(client, "o2", method="simulate_fail")
    assert r.status_code == 402 and r.get_json()["failure_reason"] == "DECLINED"


def test_gagal_melebihi_limit(client):
    r = pay(client, "o3", amount=99_000_000)
    assert r.status_code == 402 and r.get_json()["failure_reason"] == "LIMIT_EXCEEDED"


def test_validasi(client):
    assert client.post("/v1/payments", json={"order_id": "x", "amount": -1, "method": "qris"}).status_code == 400
    assert client.post("/v1/payments", json={"order_id": "x", "amount": 5, "method": "cash"}).status_code == 400


def test_refund_dan_idempoten(client):
    pay(client, "o4", 50000)
    a = client.post("/v1/payments/o4/refund").get_json()
    b = client.post("/v1/payments/o4/refund").get_json()
    assert a["status"] == "REFUNDED" and a["refund_amount"] == 50000
    assert b["idempotent_replay"]


def test_refund_tanpa_pembayaran_adalah_noop(client):
    assert client.post("/v1/payments/zzz/refund").get_json()["status"] == "NOT_REFUNDABLE"
    pay(client, "o5", method="simulate_fail")
    assert client.post("/v1/payments/o5/refund").get_json()["status"] == "NOT_REFUNDABLE"


def test_kontrak_openapi_sesuai_rute(client):
    spec = yaml.safe_load((Path(__file__).resolve().parents[1] / "openapi.yaml").read_text())
    routes = {r.rule.replace("<order_id>", "{order_id}") for r in client.application.url_map.iter_rules()}
    for p in spec["paths"]:
        assert p in routes
