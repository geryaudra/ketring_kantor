#!/usr/bin/env python3
"""Menjalankan seluruh sistem TANPA Docker (untuk pengembangan/CI cepat).

  python scripts/dev.py up            # Redis (fakeredis TCP) + 6 layanan, tunggu sampai sehat
  python scripts/dev.py stop <nama>   # matikan satu layanan (uji ketahanan)
  python scripts/dev.py start <nama>  # hidupkan lagi
  python scripts/dev.py status | down

Jalur resmi tetap `docker compose up --build`; skrip ini hanya alternatif lokal.
"""
import json
import os
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".devdata"
STATE = DATA / "state.json"
PORTS = {"gateway": 8000, "catalog": 5001, "order": 5002, "payment": 5003,
         "notification": 5004, "recommendation": 5005}
REDIS_PORT = 6390
USERS = ("budi:employee:2ebd5ec08e0dd9dd:68b49334ca06c9dd82db0eed34fbd35a575b9aa4c5c42d1d02ac25569999cbb1;"
         "sari:employee:7bf511359a41fc0f:006251aef80f245b9847cf242a6008341960e4978306dff718c701fa1c54a2ee;"
         "admin:admin:3df5a9f298c6ca61:af639fcc54258d53b665bdb45fc512f397410aa205b3d5da397f2a66e32f5166")


def env_for(name):
    e = dict(os.environ)
    e.update(
        PYTHONPATH=os.pathsep.join([
    str(ROOT / "libs" / "platform_kit"),
    str(ROOT / "services" / name)
]),
        INTERNAL_TOKEN="dev-internal-token", JWT_SECRET="dev-only-jwt-secret", GATEWAY_USERS=USERS,
        REDIS_URL=f"redis://127.0.0.1:{REDIS_PORT}/0", HTTP_TIMEOUT="2", BREAKER_RESET="5",
        CATALOG_URL=f"http://127.0.0.1:{PORTS['catalog']}", ORDER_URL=f"http://127.0.0.1:{PORTS['order']}",
        PAYMENT_URL=f"http://127.0.0.1:{PORTS['payment']}",
        NOTIFICATION_URL=f"http://127.0.0.1:{PORTS['notification']}",
        RECOMMENDATION_URL=f"http://127.0.0.1:{PORTS['recommendation']}",
        CATALOG_DB_PATH=str(DATA / "catalog.db"), ORDER_DB_PATH=str(DATA / "order.db"),
        PAYMENT_DB_PATH=str(DATA / "payment.db"), NOTIFICATION_DB_PATH=str(DATA / "notification.db"),
    )
    return e


def load():
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def save(s):
    STATE.write_text(json.dumps(s))


def healthy(port):
    try:
        return urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1).status == 200
    except Exception:
        return False


def start(name):
    (DATA / "logs").mkdir(parents=True, exist_ok=True)
    log = open(DATA / "logs" / f"{name}.log", "a")
    if name == "redis":
        code = ("from fakeredis import TcpFakeServer; "
                f"TcpFakeServer(('127.0.0.1', {REDIS_PORT}), server_type='redis').serve_forever()")
        cmd = [sys.executable, "-c", code]
        cwd = ROOT
        env = dict(os.environ)
    else:
        cmd = [sys.executable, 
               "-m", 
               "waitress", 
               "--listen", 
               f"127.0.0.1:{PORTS[name]}", 
               "wsgi:app"]
        cwd = ROOT / "services" / name
        env = env_for(name)
    p = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=log, stderr=log, start_new_session=True)
    s = load()
    s[name] = p.pid
    save(s)



def stop(name):
    s = load()
    pid = s.pop(name, None)

    if pid:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
        else:
            try:
                os.killpg(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass

    save(s)


def wait(names, timeout=30):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if all(healthy(PORTS[n]) for n in names):
            return True
        time.sleep(0.3)
    return False


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    DATA.mkdir(exist_ok=True)
    if cmd == "up":
        for n in ["redis", *PORTS]:
            start(n)
            time.sleep(0.4 if n == "redis" else 0)
        ok = wait(PORTS)
        print("semua layanan sehat" if ok else "GAGAL: lihat .devdata/logs/")
        sys.exit(0 if ok else 1)
    elif cmd == "start":
        start(sys.argv[2])
        if sys.argv[2] in PORTS:
            wait([sys.argv[2]])
    elif cmd == "stop":
        stop(sys.argv[2])
    elif cmd == "down":
        for n in list(load()):
            stop(n)
    else:
        print({n: ("up" if healthy(p) else "down") for n, p in PORTS.items()})


if __name__ == "__main__":
    main()
