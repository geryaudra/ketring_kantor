import threading
import time
from pathlib import Path

import fakeredis
import pytest
import yaml

from platform_kit.events import InMemoryBus, RedisStreamBus, consume_forever, make_event

CONFIRMED = {"order_id": "abcdef1234", "user_id": "budi", "delivery_address": "Gedung A", "total_amount": 133000,
             "lines": [{"date": "2030-01-07", "menu_name": "Nasi Ayam", "qty": 1, "time_slot": "12:00-12:30"},
                       {"date": "2030-01-08", "menu_name": "Soto", "qty": 2, "time_slot": "12:00-12:30"}]}


@pytest.fixture()
def env(tmp_path):
    from app import create_app
    app = create_app({"DB_PATH": str(tmp_path / "n.db"), "INTERNAL_TOKEN": "tok", "BUS": InMemoryBus(),
                      "START_CONSUMER": False})
    c = app.test_client()
    c.environ_base["HTTP_X_INTERNAL_TOKEN"] = "tok"
    return c, app


def test_order_confirmed_membuat_notifikasi_dan_jadwal(env):
    c, app = env
    app.extensions["handle"](make_event("order.confirmed", CONFIRMED))
    items = c.get("/v1/notifications?user_id=budi").get_json()["items"]
    assert len(items) == 1 and "terkonfirmasi" in items[0]["message"] and "133.000" in items[0]["message"]


def test_event_ganda_tidak_menghasilkan_notifikasi_ganda(env):
    c, app = env
    ev = make_event("order.confirmed", CONFIRMED)
    app.extensions["handle"](ev)
    app.extensions["handle"](ev)  # at-least-once: event bisa datang dua kali
    assert len(c.get("/v1/notifications?user_id=budi").get_json()["items"]) == 1


def test_tolerant_reader_abaikan_event_asing_dan_field_kurang(env):
    c, app = env
    app.extensions["handle"](make_event("sesuatu.baru", {"x": 1}))
    app.extensions["handle"](make_event("payment.failed", {"order_id": "zzzzzzzzzz", "user_id": "budi", "field_baru": 1}))
    kinds = [n["kind"] for n in c.get("/v1/notifications?user_id=budi").get_json()["items"]]
    assert kinds == ["payment.failed"]


def test_pembatalan_menonaktifkan_pengingat(env):
    c, app = env
    app.extensions["handle"](make_event("order.confirmed", CONFIRMED))
    assert c.post("/v1/reminders/run", json={"date": "2030-01-07"}).get_json()["reminders_sent"] == 1
    assert c.post("/v1/reminders/run", json={"date": "2030-01-07"}).get_json()["reminders_sent"] == 0  # idempoten
    app.extensions["handle"](make_event("order.cancelled", {"order_id": "abcdef1234", "user_id": "budi", "reason": "USER_CANCELLED"}))
    assert c.post("/v1/reminders/run", json={"date": "2030-01-08"}).get_json()["reminders_sent"] == 0


def test_konsumsi_redis_stream_dengan_ack():
    r = fakeredis.FakeRedis(decode_responses=True)
    bus = RedisStreamBus(r)
    bus.publish(make_event("order.cancelled", {"order_id": "o1", "user_id": "u"}))
    got, stop = [], threading.Event()
    t = threading.Thread(target=consume_forever, args=(bus, got.append, stop), daemon=True)
    t.start()
    for _ in range(50):
        if got:
            break
        time.sleep(0.1)
    stop.set()
    assert got and got[0]["type"] == "order.cancelled"
    assert r.xpending(bus.stream, bus.group)["pending"] == 0  # sudah di-ack


def test_kontrak_openapi_sesuai_rute(env):
    _, app = env
    spec = yaml.safe_load((Path(__file__).resolve().parents[1] / "openapi.yaml").read_text())
    routes = {r.rule for r in app.url_map.iter_rules()}
    assert set(spec["paths"]) <= routes
