import json
from pathlib import Path

import pytest
import yaml

from app.model import Recommender, train

ROOT = Path(__file__).resolve().parents[1]
CANDS = [
    {"id": 1, "name": "Ayam Bakar", "category": "nasi-ayam", "price": 28000, "tags": ["halal"]},
    {"id": 2, "name": "Geprek", "category": "nasi-ayam", "price": 25000, "tags": ["halal", "pedas"]},
    {"id": 3, "name": "Gudeg", "category": "nasi-tradisional", "price": 27000, "tags": ["halal"]},
    {"id": 7, "name": "Gado-gado", "category": "sayur", "price": 22000, "tags": ["vegetarian", "halal"]},
    {"id": 8, "name": "Tahu Tempe", "category": "sayur", "price": 21000, "tags": ["vegetarian", "halal"]},
    {"id": 12, "name": "Salad", "category": "ringan", "price": 23000, "tags": ["vegetarian", "halal"]},
]


@pytest.fixture()
def client():
    from app import create_app
    app = create_app({"MODEL_PATH": str(ROOT / "models" / "recommender-v1.json"), "INTERNAL_TOKEN": "tok"})
    c = app.test_client()
    c.environ_base["HTTP_X_INTERNAL_TOKEN"] = "tok"
    return c


def test_train_menghasilkan_model_berversi_dan_deterministik():
    rows = [{"user_id": "a", "week": 0, "weekday": 0, "menu_id": 1}, {"user_id": "a", "week": 0, "weekday": 1, "menu_id": 2},
            {"user_id": "b", "week": 0, "weekday": 0, "menu_id": 1}, {"user_id": "b", "week": 0, "weekday": 1, "menu_id": 2}]  # 1 dan 2 selalu bersama
    m = train(rows, "t1")
    assert m["version"] == "t1" and m["neighbors"]["1"]["2"] == pytest.approx(1.0)
    assert train(rows)["data_sha256"] == m["data_sha256"]


def test_model_terpasang_punya_metadata(client):
    r = client.get("/v1/model").get_json()
    assert r["model"]["version"] == "v1" and r["model"]["n_rows"] > 1000 and len(r["limitations"]) >= 4


def test_rekomendasi_personal_mengikuti_riwayat(client):
    # riwayat pecinta tradisional/pedas vs pecinta sayur harus menghasilkan peringkat teratas berbeda
    sehat = client.post("/v1/recommendations/menu", json={"candidates": CANDS, "history": [7, 8]}).get_json()
    pedas = client.post("/v1/recommendations/menu", json={"candidates": CANDS, "history": [2, 1]}).get_json()
    top2_sehat = {i["menu_id"] for i in sehat["items"][:2]}
    assert top2_sehat & {7, 8, 12}  # selera sehat -> setidaknya satu menu sayur/ringan di dua teratas
    assert pedas["items"][0]["menu_id"] in (1, 2)  # selera pedas -> ayam di puncak
    assert [i["menu_id"] for i in sehat["items"]] != [i["menu_id"] for i in pedas["items"]]
    assert not sehat["cold_start"] and "limitations" in sehat


def test_cold_start_memakai_popularitas(client):
    r = client.post("/v1/recommendations/menu", json={"candidates": CANDS}).get_json()
    assert r["cold_start"] and "belum ada riwayat" in r["items"][0]["reason"]


def test_menu_tak_dikenal_mendapat_skor_netral_tanpa_error(client):
    r = client.post("/v1/recommendations/menu", json={"candidates": [{"id": 999, "name": "Baru"}] + CANDS, "limit": 20}).get_json()
    assert any(i["menu_id"] == 999 for i in r["items"])


def test_rencana_mingguan_5_hari_bervariasi(client):
    r = client.post("/v1/recommendations/weekly-plan", json={"candidates": CANDS, "history": [1]}).get_json()
    plan = r["plan"]
    assert [p["weekday"] for p in plan] == ["Senin", "Selasa", "Rabu", "Kamis", "Jumat"]
    ids = [p["menu_id"] for p in plan]
    assert len(set(ids)) == 5  # 6 kandidat -> tidak ada menu berulang dalam seminggu


def test_rencana_menghormati_filter_pantangan(client):
    r = client.post("/v1/recommendations/weekly-plan", json={
        "candidates": CANDS, "preferences": {"require_tags": ["vegetarian"], "exclude_tags": ["pedas"]}}).get_json()
    assert {p["menu_id"] for p in r["plan"]} <= {7, 8, 12}
    assert len(r["plan"]) == 5  # kandidat lebih sedikit dari hari -> boleh berulang


def test_kandidat_kosong_422(client):
    r = client.post("/v1/recommendations/weekly-plan", json={"candidates": CANDS, "preferences": {"max_price": 1}})
    assert r.status_code == 422


def test_degradasi_bila_model_hilang(tmp_path):
    from app import create_app
    app = create_app({"MODEL_PATH": str(tmp_path / "tidak-ada.json")})
    c = app.test_client()
    assert c.get("/health").status_code == 200  # proses tetap hidup
    assert c.get("/v1/model").status_code == 503


def test_model_berkas_valid_json():
    m = json.loads((ROOT / "models" / "recommender-v1.json").read_text())
    assert Recommender(m).meta["version"] == "v1"


def test_kontrak_openapi_sesuai_rute(client):
    spec = yaml.safe_load((ROOT / "openapi.yaml").read_text())
    routes = {r.rule for r in client.application.url_map.iter_rules()}
    assert set(spec["paths"]) <= routes
