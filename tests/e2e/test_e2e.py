"""Uji ujung-ke-ujung terhadap sistem yang berjalan (docker compose atau scripts/dev.py).

Jalankan:  E2E_BASE_URL=http://localhost:8000 pytest tests/e2e -v
"""
import time

import requests


def order_body(days, method="qris", menu=1, slot="12:00-12:30"):
    return {"company_name": "PT Contoh Sejahtera", "delivery_address": "Gedung Cendana Lt 5, Yogyakarta",
            "payment_method": method,
            "lines": [{"date": d, "menu_id": menu, "qty": 1, "time_slot": slot} for d in days]}


def availability(base, h, day, menu_id):
    items = requests.get(f"{base}/api/v1/availability", params={"date": day}, headers=h, timeout=5).json()["items"]
    return next(i["available"] for i in items if i["menu_id"] == menu_id)


def wait_for(fn, timeout=15):
    t0 = time.time()
    while time.time() - t0 < timeout:
        v = fn()
        if v:
            return v
        time.sleep(0.5)
    return None


def test_tanpa_token_ditolak(base):
    assert requests.get(f"{base}/api/v1/menus", timeout=5).status_code == 401


def test_gateway_ready(base):
    r = requests.get(f"{base}/ready", timeout=10)
    assert r.status_code == 200, r.text


def test_skenario_1_pesanan_5_hari_sukses(base, budi, week):
    ws, days = week
    before = availability(base, budi, days[0], 1)
    r = requests.post(f"{base}/api/v1/orders", json=order_body(days), headers=budi, timeout=10)
    assert r.status_code == 201, r.text
    o = r.json()
    assert o["status"] == "CONFIRMED" and o["full_week"] and o["discount"] > 0
    assert availability(base, budi, days[0], 1) == before - 1  # stok berkurang
    sched = requests.get(f"{base}/api/v1/schedule", params={"week_start": ws.isoformat()}, headers=budi, timeout=5).json()
    assert sched["days_covered"] == 5
    # jalur asinkron: event -> Redis Stream -> Notifikasi
    got = wait_for(lambda: [n for n in requests.get(f"{base}/api/v1/notifications", headers=budi, timeout=5).json()["items"]
                            if n["order_id"] == o["id"] and n["kind"] == "order.confirmed"])
    assert got, "notifikasi order.confirmed tidak muncul"
    dash = requests.get(f"{base}/api/v1/dashboard", params={"week_start": ws.isoformat()}, headers=budi, timeout=10).json()
    assert dash["schedule"]["days_covered"] == 5 and dash["recommendations"] and dash["degraded"] == {}


def test_skenario_2_pembayaran_gagal_stok_dikompensasi(base, budi, week):
    ws, days = week
    before = availability(base, budi, days[0], 2)
    r = requests.post(f"{base}/api/v1/orders", json=order_body(days, method="simulate_fail", menu=2), headers=budi, timeout=10)
    assert r.status_code == 402, r.text
    o = r.json()
    assert o["status"] == "CANCELLED" and o["failure_reason"] == "PAYMENT_FAILED"
    steps = [(s["step"], s["status"]) for s in o["saga"]]
    assert ("reserve_stock", "OK") in steps and ("charge_payment", "FAILED") in steps and ("release_stock", "OK") in steps
    assert availability(base, budi, days[0], 2) == before  # stok kembali penuh
    got = wait_for(lambda: [n for n in requests.get(f"{base}/api/v1/notifications", headers=budi, timeout=5).json()["items"]
                            if n["order_id"] == o["id"] and n["kind"] == "payment.failed"])
    assert got


def test_pembatalan_mengembalikan_stok_dan_dana(base, budi, week):
    ws, days = week
    before = availability(base, budi, days[1], 3)
    o = requests.post(f"{base}/api/v1/orders", json=order_body(days[1:3], menu=3), headers=budi, timeout=10).json()
    assert o["status"] == "CONFIRMED"
    r = requests.post(f"{base}/api/v1/orders/{o['id']}/cancel", headers=budi, timeout=10)
    assert r.status_code == 200 and r.json()["status"] == "CANCELLED"
    assert availability(base, budi, days[1], 3) == before


def test_pesanan_orang_lain_tidak_terlihat(base, budi, sari, week):
    _, days = week
    o = requests.post(f"{base}/api/v1/orders", json=order_body(days[:1], menu=4), headers=budi, timeout=10).json()
    assert requests.get(f"{base}/api/v1/orders/{o['id']}", headers=sari, timeout=5).status_code == 404


def test_validasi_akhir_pekan_dan_rekap_dapur(base, budi, admin, week):
    ws, days = week
    r = requests.post(f"{base}/api/v1/orders", json=order_body([(ws.replace(day=ws.day) if False else days[4])] ), headers=budi, timeout=10)
    assert r.status_code == 201
    from datetime import date, timedelta
    sat = (date.fromisoformat(days[4]) + timedelta(days=1)).isoformat()
    bad = requests.post(f"{base}/api/v1/orders", json=order_body([sat]), headers=budi, timeout=10)
    assert bad.status_code == 422
    assert requests.get(f"{base}/api/v1/admin/kitchen", params={"date": days[4]}, headers=budi, timeout=5).status_code == 403
    k = requests.get(f"{base}/api/v1/admin/kitchen", params={"date": days[4]}, headers=admin, timeout=5).json()
    assert k["total_portions"] >= 1


def test_saran_menu_mingguan(base, budi, week):
    ws, _ = week
    r = requests.get(f"{base}/api/v1/weekly-plan/suggest", params={"week_start": ws.isoformat(), "vegetarian": "true"},
                     headers=budi, timeout=10).json()
    assert len(r["days"]) == 5 and r["source"].startswith("ai:")


# ---------------- uji ketahanan (butuh E2E_STOP_CMD/E2E_START_CMD) ----------------
def test_skenario_3_ai_mati_sistem_tetap_melayani(base, budi, week, chaos):
    ws, days = week
    chaos.kill("recommendation")
    try:
        d = requests.get(f"{base}/api/v1/dashboard", params={"week_start": ws.isoformat()}, headers=budi, timeout=15)
        assert d.status_code == 200 and "recommendation" in d.json()["degraded"]
        p = requests.get(f"{base}/api/v1/weekly-plan/suggest", params={"week_start": ws.isoformat()}, headers=budi, timeout=15).json()
        assert p["source"] == "fallback-rotation" and len(p["days"]) == 5
        r = requests.post(f"{base}/api/v1/orders", json=order_body(days[:2], menu=5), headers=budi, timeout=15)
        assert r.status_code == 201, r.text  # fungsi inti tidak terganggu
    finally:
        chaos.revive("recommendation")


def test_notifikasi_mati_pesanan_tetap_jalan_lalu_event_terkirim_saat_pulih(base, budi, week, chaos):
    _, days = week
    chaos.kill("notification")
    try:
        r = requests.post(f"{base}/api/v1/orders", json=order_body(days[:1], menu=6), headers=budi, timeout=15)
        assert r.status_code == 201
        oid = r.json()["id"]
    finally:
        chaos.revive("notification")
    got = wait_for(lambda: [n for n in requests.get(f"{base}/api/v1/notifications", headers=budi, timeout=5).json()["items"]
                            if n["order_id"] == oid], timeout=30)
    assert got, "event harus tetap sampai setelah konsumen pulih (Redis Stream menahan pesan)"


def test_pembayaran_mati_stok_dilepas_dan_refund_tertunda_lalu_pulih_otomatis(base, budi, week, chaos):
    """Hasil tagihan tidak diketahui saat Pembayaran mati: stok langsung dilepas, refund ditunda
    (COMPENSATION_PENDING) lalu diselesaikan rekonsiliasi latar belakang setelah Pembayaran pulih."""
    _, days = week
    before = availability(base, budi, days[2], 7)
    chaos.kill("payment")
    try:
        r = requests.post(f"{base}/api/v1/orders", json=order_body(days[2:3], menu=7), headers=budi, timeout=30)
        assert r.status_code == 503, r.text
        oid = r.json()["id"]
        assert r.json()["status"] == "COMPENSATION_PENDING"
        assert requests.get(f"{base}/api/v1/menus", headers=budi, timeout=5).status_code == 200  # katalog tak terganggu
        assert availability(base, budi, days[2], 7) == before  # stok sudah dilepas walau refund tertunda
    finally:
        chaos.revive("payment")

    def done():
        o = requests.get(f"{base}/api/v1/orders/{oid}", headers=budi, timeout=5).json()
        return o if o["status"] == "CANCELLED" else None
    # breaker Pembayaran di layanan Pesanan perlu <=10 dtk untuk half-open, lalu rekonsiliasi berjalan tiap 2 dtk
    o = wait_for(done, timeout=40)
    assert o, "rekonsiliasi harus menuntaskan kompensasi setelah Pembayaran pulih"
    assert ("refund_payment", "OK") in [(s["step"], s["status"]) for s in o["saga"]]
