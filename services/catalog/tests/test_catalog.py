import threading
from pathlib import Path

import yaml

D = "2030-01-07"  # Senin
SAT = "2030-01-05"


def test_health_tanpa_token(client):
    c = client.application.test_client()
    assert c.get("/health").status_code == 200


def test_token_internal_wajib(client):
    c = client.application.test_client()
    assert c.get("/v1/menus").status_code == 401


def test_list_menu_dan_filter_tag(client):
    r = client.get("/v1/menus").get_json()
    assert r["count"] >= 10
    veg = client.get("/v1/menus?tag=vegetarian").get_json()["items"]
    assert veg and all("vegetarian" in m["tags"] for m in veg)


def test_menu_tidak_ada(client):
    assert client.get("/v1/menus/9999").status_code == 404


def test_availability_hanya_hari_kerja(client):
    assert client.get(f"/v1/availability?date={SAT}").status_code == 422
    assert client.get("/v1/availability?date=xx").status_code == 400
    ok = client.get(f"/v1/availability?date={D}").get_json()
    assert ok["items"][0]["available"] == ok["items"][0]["quota"]


def test_quote_harga_resmi(client):
    r = client.post("/v1/quote", json={"items": [{"menu_id": 1, "date": D, "qty": 2}]})
    assert r.status_code == 200
    assert r.get_json()["items"][0]["unit_price"] == 28000


def test_reserve_mengurangi_availability_dan_idempoten(client):
    body = {"order_id": "o1", "items": [{"menu_id": 1, "date": D, "qty": 5}]}
    assert client.post("/v1/stock/reserve", json=body).status_code == 201
    again = client.post("/v1/stock/reserve", json=body)
    assert again.status_code == 200 and again.get_json()["idempotent_replay"]
    av = client.get(f"/v1/availability?date={D}").get_json()["items"][0]
    assert av["available"] == av["quota"] - 5  # tidak terhitung dua kali


def test_reserve_ditolak_jika_stok_kurang_dan_atomik(client):
    body = {"order_id": "o2", "items": [
        {"menu_id": 2, "date": D, "qty": 1}, {"menu_id": 1, "date": D, "qty": 999}]}
    r = client.post("/v1/stock/reserve", json=body)
    assert r.status_code == 409
    av = {i["menu_id"]: i for i in client.get(f"/v1/availability?date={D}").get_json()["items"]}
    assert av[2]["available"] == av[2]["quota"]  # menu 2 tidak ikut tereservasi (all-or-nothing)


def test_release_adalah_kompensasi_idempoten(client):
    client.post("/v1/stock/reserve", json={"order_id": "o3", "items": [{"menu_id": 3, "date": D, "qty": 4}]})
    r1 = client.post("/v1/stock/release", json={"order_id": "o3"}).get_json()
    r2 = client.post("/v1/stock/release", json={"order_id": "o3"}).get_json()
    assert r1["released_lines"] == 1 and r2["released_lines"] == 0
    av = {i["menu_id"]: i for i in client.get(f"/v1/availability?date={D}").get_json()["items"]}
    assert av[3]["available"] == av[3]["quota"]
    # reservasi yang sudah dilepas tidak boleh dihidupkan ulang
    again = client.post("/v1/stock/reserve", json={"order_id": "o3", "items": [{"menu_id": 3, "date": D, "qty": 1}]})
    assert again.status_code == 409


def test_tidak_oversell_saat_paralel(client):
    app = client.application
    quota = client.get("/v1/menus/4").get_json()["daily_quota"]  # 30
    results = []

    def worker(i):
        c = app.test_client()
        c.environ_base["HTTP_X_INTERNAL_TOKEN"] = "tok"
        r = c.post("/v1/stock/reserve", json={"order_id": f"p{i}", "items": [{"menu_id": 4, "date": D, "qty": 10}]})
        results.append(r.status_code)

    ts = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert results.count(201) == quota // 10
    assert results.count(409) == 8 - quota // 10


def test_kontrak_openapi_sesuai_rute(client):
    spec = yaml.safe_load((Path(__file__).resolve().parents[1] / "openapi.yaml").read_text())
    routes = {r.rule.replace("<int:", "{").replace(">", "}") for r in client.application.url_map.iter_rules()}
    for p in spec["paths"]:
        assert p in routes, f"{p} ada di OpenAPI tapi tidak di kode"
