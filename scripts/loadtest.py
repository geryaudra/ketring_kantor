#!/usr/bin/env python3
"""Uji beban ringan lewat gateway; melaporkan p50/p95/p99 dan error rate.

  python scripts/loadtest.py --base http://localhost:8000 --n 300 --c 10
"""
import argparse
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import requests


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(int(len(xs) * p), len(xs) - 1)]


def bench(name, fn, n, c):
    lat, err = [], 0

    def one(_):
        t = time.perf_counter()
        try:
            ok = fn()
        except Exception:
            ok = False
        return (time.perf_counter() - t) * 1000, ok

    t0 = time.perf_counter()
    with ThreadPoolExecutor(c) as ex:
        for ms, ok in ex.map(one, range(n)):
            lat.append(ms)
            err += (not ok)
    dur = time.perf_counter() - t0
    print(f"| {name} | {n} | {c} | {n / dur:.0f} | {statistics.median(lat):.1f} | {pct(lat, .95):.1f} | "
          f"{pct(lat, .99):.1f} | {100 * err / n:.1f}% |")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--n", type=int, default=300)
    ap.add_argument("--c", type=int, default=10)
    ap.add_argument("--user", default="budi")
    ap.add_argument("--password", default="budi12345")
    a = ap.parse_args()
    tok = requests.post(f"{a.base}/auth/login", json={"username": a.user, "password": a.password}).json()["access_token"]
    H = {"Authorization": f"Bearer {tok}"}
    ws = date.today() + timedelta(days=7 - date.today().weekday() + 7 * 600)
    print("| Skenario | N | Konkurensi | req/s | p50 ms | p95 ms | p99 ms | error |\n|---|---|---|---|---|---|---|---|")
    bench("GET /menus (proksi)", lambda: requests.get(f"{a.base}/api/v1/menus", headers=H, timeout=10).ok, a.n, a.c)
    bench("GET /dashboard (komposit 4 layanan)",
          lambda: requests.get(f"{a.base}/api/v1/dashboard", params={"week_start": ws.isoformat()}, headers=H, timeout=10).ok, a.n, a.c)
    bench("GET /weekly-plan/suggest (komposit+AI)",
          lambda: requests.get(f"{a.base}/api/v1/weekly-plan/suggest", params={"week_start": ws.isoformat()}, headers=H, timeout=10).ok, a.n, a.c)
    cnt = {"i": 0}

    def order():
        cnt["i"] += 1
        d = ws + timedelta(days=7 * (cnt["i"] // 40) + cnt["i"] % 5)
        body = {"delivery_address": "Gedung Uji", "payment_method": "qris",
                "lines": [{"date": d.isoformat(), "menu_id": 1 + cnt["i"] % 12, "qty": 1, "time_slot": "12:00-12:30"}]}
        return requests.post(f"{a.base}/api/v1/orders", json=body, headers=H, timeout=20).status_code in (201, 409)
    bench("POST /orders (Saga 3 layanan)", order, min(a.n, 100), a.c)
