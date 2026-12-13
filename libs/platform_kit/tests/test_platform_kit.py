import json
import logging

import pytest
import requests
import responses
from flask import Flask

from platform_kit.events import InMemoryBus, make_event
from platform_kit.logging_utils import JsonFormatter, init_observability
from platform_kit.resilience import CircuitBreaker, CircuitOpenError, ServiceClient, ServiceUnavailable

U = "http://svc:5000"


class Clock:
    t = 0.0

    def __call__(self):
        return self.t


@responses.activate
def test_retry_dengan_exponential_backoff():
    responses.add(responses.GET, f"{U}/x", status=503)
    responses.add(responses.GET, f"{U}/x", status=503)
    responses.add(responses.GET, f"{U}/x", json={"ok": 1}, status=200)
    sleeps = []
    c = ServiceClient("svc", U, retries=3, backoff_base=0.2, sleep=sleeps.append,
                      breaker=CircuitBreaker("svc", failure_threshold=10))
    assert c.get("/x").json() == {"ok": 1}
    assert len(sleeps) == 2
    assert 0.1 <= sleeps[0] <= 0.2 and 0.2 <= sleeps[1] <= 0.4  # tumbuh eksponensial (dengan jitter)


@responses.activate
def test_4xx_tidak_di_retry_karena_galat_bisnis():
    responses.add(responses.POST, f"{U}/pay", status=402)
    c = ServiceClient("svc", U, retries=3, sleep=lambda s: None)
    assert c.post("/pay").status_code == 402
    assert len(responses.calls) == 1


@responses.activate
def test_gagal_setelah_retry_habis():
    responses.add(responses.GET, f"{U}/x", body=requests.ConnectionError("down"))
    c = ServiceClient("svc", U, retries=2, sleep=lambda s: None, breaker=CircuitBreaker("svc", 99))
    with pytest.raises(ServiceUnavailable):
        c.get("/x")
    assert len(responses.calls) == 3


def test_circuit_breaker_siklus_closed_open_halfopen_closed():
    clk = Clock()
    b = CircuitBreaker("x", failure_threshold=2, reset_timeout=10, clock=clk)
    assert b.state == "closed"
    b.record_failure(); b.record_failure()  # noqa: E702
    assert b.state == "open" and not b.allow()
    clk.t = 11
    assert b.state == "half_open" and b.allow()
    b.record_failure()  # uji coba gagal -> kembali terbuka
    assert b.state == "open"
    clk.t = 25
    assert b.state == "half_open"
    b.record_success()
    assert b.state == "closed"


@responses.activate
def test_client_menolak_cepat_saat_sirkuit_terbuka():
    responses.add(responses.GET, f"{U}/x", status=500)
    c = ServiceClient("svc", U, retries=0, sleep=lambda s: None, breaker=CircuitBreaker("svc", 2, 60))
    for _ in range(2):
        with pytest.raises(ServiceUnavailable):
            c.get("/x")
    with pytest.raises(CircuitOpenError):
        c.get("/x")
    assert len(responses.calls) == 2


def test_log_json_memuat_trace_id_dan_endpoint_standar(caplog):
    app = Flask(__name__)
    init_observability(app, "demo", internal_token="t")

    @app.get("/ping")
    def ping():
        return "pong"

    c = app.test_client()
    assert c.get("/health").get_json() == {"status": "ok", "service": "demo"}
    assert c.get("/ping").status_code == 401  # token internal wajib
    r = c.get("/ping", headers={"X-Internal-Token": "t", "X-Trace-Id": "abc"})
    assert r.headers["X-Trace-Id"] == "abc"
    assert "http_requests_total" in c.get("/metrics").get_data(as_text=True)
    rec = logging.LogRecord("demo", logging.INFO, "f", 1, "pesan", None, None)
    rec.fields = {"order_id": "o1"}
    out = json.loads(JsonFormatter("demo").format(rec))
    assert out["service"] == "demo" and out["order_id"] == "o1" and out["msg"] == "pesan"


def test_event_envelope_berversi():
    ev = make_event("order.confirmed", {"a": 1}, trace_id="t1")
    assert ev["version"] == 1 and ev["trace_id"] == "t1" and ev["event_id"]
    bus = InMemoryBus()
    bus.publish(ev)
    assert bus.drain()[0][1]["type"] == "order.confirmed"


@responses.activate
def test_override_retries_nol_dan_pass_through_5xx():
    responses.add(responses.POST, f"{U}/x", json={"msg": "isi bisnis"}, status=503)
    c = ServiceClient("svc", U, retries=3, sleep=lambda s: None, breaker=CircuitBreaker("svc", 99))
    r = c.post("/x", retries=0, raise_on_5xx=False)
    assert r.status_code == 503 and r.json() == {"msg": "isi bisnis"} and len(responses.calls) == 1
    with pytest.raises(ServiceUnavailable):
        c.post("/x", retries=0)  # perilaku bawaan tetap: 5xx = galat teknis
