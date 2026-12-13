# Ketring Kantor - katering UMKM untuk pekerja kantoran (jadwal 5 hari kerja)

Prototipe sistem **microservices** Python/Flask untuk Tugas Proyek Kelompok *Inovasi Solusi Teknologi berbasis AI (IF2578603)*. Karyawan/HR kantor memesan makan siang **Senin-Jumat** dalam satu pesanan mingguan; UMKM melihat rekap produksi harian. Domain ini diusulkan menggantikan skenario kampus (ADR-008).

## Jalankan (satu perintah)
```bash
docker compose up --build        # gateway di http://localhost:8000
# atau, tanpa Docker (Redis tiruan):  python scripts/dev.py up
```
Akun demo: `budi / budi12345`, `sari / sari12345` (karyawan), `admin / admin12345` (UMKM). Ganti semuanya lewat `.env` (lihat `.env.example`) sebelum dipakai di luar lokal.

## Coba cepat
```bash
TOKEN=$(curl -s localhost:8000/auth/login -H 'content-type: application/json' \
  -d '{"username":"budi","password":"budi12345"}' | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")
# saran menu 5 hari (AI), lalu pesan paket Senin-Jumat
curl -s "localhost:8000/api/v1/weekly-plan/suggest?week_start=2030-01-07" -H "Authorization: Bearer $TOKEN"
curl -s localhost:8000/api/v1/orders -H "Authorization: Bearer $TOKEN" -H 'content-type: application/json' \
  -H 'Idempotency-Key: demo-1' -d '{"company_name":"PT Contoh","delivery_address":"Gedung A Lt 3","payment_method":"qris",
  "lines":[{"date":"2030-01-07","menu_id":1,"time_slot":"12:00-12:30"},{"date":"2030-01-08","menu_id":5,"time_slot":"12:00-12:30"},
           {"date":"2030-01-09","menu_id":7,"time_slot":"12:00-12:30"},{"date":"2030-01-10","menu_id":3,"time_slot":"12:00-12:30"},
           {"date":"2030-01-11","menu_id":9,"time_slot":"12:00-12:30"}]}'
```
(Gunakan tanggal Senin-Jumat minimal H-1 dari hari ini; atau set `APP_FAKE_TODAY`.) Pembayaran gagal: `"payment_method":"simulate_fail"`.

## Layanan
| Layanan | Peran | Data |
|---|---|---|
| `gateway` | BFF: JWT, perutean, `/dashboard`, `/weekly-plan/suggest` | - |
| `catalog` | menu, harga, kuota harian, reservasi stok atomik | `catalog.db` |
| `order` | pesanan mingguan 5 hari, Saga + kompensasi, outbox, rekap dapur | `order.db` |
| `payment` | simulasi bayar/refund idempoten | `payment.db` |
| `notification` | konsumen event, notifikasi & pengingat | `notification.db` |
| `recommendation` | rekomendasi menu & rencana 5 hari (model JSON berversi) | berkas model |
| `libs/platform_kit` | log JSON, trace id, retry/backoff, circuit breaker, event bus | - |

Arsitektur, Saga, dan pemetaan 12 syarat wajib: [`docs/arsitektur.md`](docs/arsitektur.md).

## Tes
```bash
make install && make test      # 73 tes unit (+ tes kontrak OpenAPI)
make cov                       # cakupan 84-95% per layanan
make e2e                       # 11 tes ujung-ke-ujung + chaos terhadap docker compose
python scripts/dev.py up && E2E_BASE_URL=http://127.0.0.1:8000 E2E_STOP_CMD="python scripts/dev.py stop {svc}" \
  E2E_START_CMD="python scripts/dev.py start {svc}" pytest tests/e2e -v
make load                      # uji beban (latensi p50/p95/p99)
```

## Status deliverable (jujur)
| Deliverable | Status |
|---|---|
| Repositori: kode, compose, README, OpenAPI, tes, CI | **Ada.** Tes unit + E2E + chaos dijalankan nyata sebagai proses lokal. `docker compose up` dan CI GitHub **belum diuji** (Docker tidak tersedia saat pembuatan) - jalankan sekali dan perbaiki bila ada selisih |
| Dokumen desain, ADR, risiko, evaluasi (bahan Bab 2-6) | **Ada** di `docs/` (draf; perlu ditinjau dan diperkaya kelompok) |
| Laporan PDF | Belum: rakit dari `docs/laporan/README.md`; Bab 1 dan 7 ditulis sendiri |
| Digital storytelling (Steller/Sway) | Naskah ada (`docs/storytelling.md`); belum dibuat di Steller/Sway |
| Video demo <= 5 menit, slide presentasi | Belum |
| Log kontribusi, penilaian sejawat, riwayat git/PR | Templat ada; **harus diisi dari kerja nyata anggota** (jangan diisi perkiraan) |
| Bonus SOAP | Belum |

## Keterbatasan yang diketahui
SQLite (satu penulis; ganti ke PostgreSQL untuk produksi), data AI sintetis, tanpa rate-limit login/rotasi kunci, pembayaran hanya simulasi, uji beban dilakukan di satu mesin. Lihat `docs/register-risiko.md`.
