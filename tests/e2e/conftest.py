import os
import random
import subprocess
from datetime import date, timedelta

import pytest
import requests

BASE = os.environ.get("E2E_BASE_URL", "http://localhost:8000")


def next_monday(d):
    return d + timedelta(days=7 - d.weekday())


@pytest.fixture(scope="session")
def base():
    return BASE


@pytest.fixture()
def week():
    """Minggu acak jauh di depan supaya kuota antar-run tidak saling mengganggu."""
    ws = next_monday(date.today()) + timedelta(days=7 * random.randint(3, 400))
    return ws, [(ws + timedelta(days=i)).isoformat() for i in range(5)]


def _login(user, pw):
    r = requests.post(f"{BASE}/auth/login", json={"username": user, "password": pw}, timeout=5)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="session")
def budi():
    return _login(os.environ.get("E2E_USER", "budi"), os.environ.get("E2E_PASS", "budi12345"))


@pytest.fixture(scope="session")
def sari():
    return _login("sari", os.environ.get("E2E_PASS2", "sari12345"))


@pytest.fixture(scope="session")
def admin():
    return _login("admin", os.environ.get("E2E_ADMIN_PASS", "admin12345"))


def run(cmd):
    subprocess.run(cmd, shell=True, check=True, capture_output=True)


@pytest.fixture()
def chaos():
    """Matikan/hidupkan layanan. Contoh: E2E_STOP_CMD='docker compose stop {svc}' E2E_START_CMD='docker compose start {svc}'."""
    stop, start = os.environ.get("E2E_STOP_CMD"), os.environ.get("E2E_START_CMD")
    if not stop or not start:
        pytest.skip("set E2E_STOP_CMD dan E2E_START_CMD untuk menjalankan uji chaos")
    stopped = []

    class C:
        def kill(self, svc):
            run(stop.format(svc=svc))
            stopped.append(svc)

        def revive(self, svc):
            run(start.format(svc=svc))
            stopped.remove(svc)

    c = C()
    yield c
    for svc in list(stopped):
        run(start.format(svc=svc))
