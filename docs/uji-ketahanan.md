# Uji ketahanan (chaos) - hasil nyata

Dijalankan dengan `tests/e2e` dan `E2E_STOP_CMD="python scripts/dev.py stop {svc}"` (proses benar-benar dimatikan, bukan di-mock). Ulangi di compose dengan `make e2e`.

| Skenario | Yang dimatikan | Hasil teramati | Status |
|---|---|---|---|
| 1 Pesanan sukses | - | CONFIRMED, diskon 5% paket 5 hari, stok berkurang, jadwal 5 hari terisi, notifikasi tiba via Redis Stream | Lulus |
| 2 Pembayaran gagal | - (simulate_fail) | HTTP 402, status CANCELLED, jejak Saga memuat `release_stock OK`, stok kembali persis seperti sebelum | Lulus |
| 3a AI mati | Rekomendasi | dashboard 200 dengan `degraded.recommendation`; saran menu memakai `fallback-rotation`; pesanan tetap 201 | Lulus |
| 3b Notifikasi mati | Notifikasi | pesanan tetap 201; setelah Notifikasi hidup, event yang tertahan di stream terkonsumsi dan notifikasi muncul | Lulus |
| 3c Pembayaran mati | Pembayaran | 503, stok langsung dilepas, status COMPENSATION_PENDING (refund belum bisa dikonfirmasi); katalog tetap melayani; setelah Pembayaran pulih rekonsiliasi menuntaskan jadi CANCELLED + `refund_payment OK` | Lulus |

## Temuan perbaikan (ditemukan oleh uji, bukan oleh perencanaan)
1. Gateway meng-*retry* `POST /orders` -> risiko pesanan ganda. Diperbaiki: tanpa retry pada metode non-GET, tes regresi ditambahkan.
2. Respons 503 bermuatan bisnis dari Pesanan dibuang menjadi pesan generik. Diperbaiki: `raise_on_5xx=False` pada proksi.
3. Timeout gateway 2 dtk lebih pendek dari durasi Saga saat kegagalan; ditambah `ORDER_TIMEOUT=15`.
4. Alat uji `stop` belum menunggu proses mati (uji flaky); sekarang menunggu.
