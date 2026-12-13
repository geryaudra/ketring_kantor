# Bab 6 (draf): Evaluasi kritis monolit vs microservices

Angka diukur pada **satu mesin sandbox** (proses lokal via `scripts/dev.py`, Redis tiruan), bukan di docker compose. Kelompok wajib mengulang `make load` pada compose dan mengganti kolom "diukur".

## Perbandingan
| Dimensi | Monolit (skenario awal) | Microservices (prototipe ini) | Diukur / sumber |
|---|---|---|---|
| Build/tes | satu pipeline | 7 unit tes paralel di CI; 73 tes unit + 11 E2E | tes unit 6 layanan < 1 dtk masing-masing; E2E 24 dtk (termasuk 3 skenario chaos) |
| Deploy | semua sekaligus | mandiri per layanan | desain; waktu `docker compose build`: **isi kelompok** |
| Skala per modul | seluruh aplikasi | replika hanya Katalog/Pesanan saat puncak | desain (SQLite membatasi, lihat R-08) |
| Latensi | pemanggilan fungsi lokal | tambahan hop jaringan | lihat tabel di bawah |
| Konsistensi data | transaksi ACID tunggal | eventual (Saga + outbox) | uji E2E skenario 2 & Pembayaran mati |
| Beban operasional | rendah | 7 kontainer, log/metrik terpisah | R-01 |
| Kompetensi | umum | idempotensi, Saga, resilience | R-05 |

## Uji beban ringan (300 permintaan, konkurensi 10, tanpa galat)
| Skenario | req/s | p50 ms | p95 ms | p99 ms |
|---|---|---|---|---|
| GET /menus (proksi) | 316 | 31.0 | 45.7 | 54.0 |
| GET /dashboard (komposit 4 layanan) | 92 | 105.1 | 143.4 | 180.6 |
| GET /weekly-plan/suggest (komposit+AI) | 64 | 154.1 | 197.6 | 223.4 |
| POST /orders (Saga, 100 permintaan) | 55 | 140.1 | 379.5 | 834.7 |

Latensi bersifat aditif: dashboard (komposit dengan pemanggilan paralel) ~3x proksi biasa; Saga ~3x lebih lambat dengan ekor panjang (p99 834 ms) akibat serialisasi penulisan SQLite + 5 panggilan HTTP berurutan. Ini harga nyata pemecahan, dan kandidat optimasi pertama (PostgreSQL, batching).

## Gejala *distributed monolith* (MOD 6.4)
| Gejala | Status |
|---|---|
| Rilis satu layanan memaksa rilis lain | Tidak untuk layanan; **ya sebagian untuk platform_kit** (ADR-007) |
| Layanan berbagi DB | Tidak |
| Rantai sinkron panjang | Pesanan -> Katalog & Pembayaran (maks. 2 hop, ber-timeout) |
| Perubahan skema serempak | Tidak; field opsional + tolerant reader |
| Tidak bisa dites sendiri | Tidak; tiap layanan dites terisolasi dengan mock HTTP |
| Orkestrator "dewa" | **Risiko**: Pesanan memegang aturan jadwal + Saga (R-03) |

## Jawaban: apakah pemecahan ini layak?
**Sebagian.** Untuk UMKM dengan puluhan pelanggan kantor dan 1-3 pengembang, modular monolith (satu deploy, modul terpisah, satu DB dengan skema per modul) kemungkinan lebih murah. Microservices layak bila (a) lonjakan jam penutupan pesanan benar-benar memerlukan skala Katalog/Pesanan terpisah, (b) layanan AI berkembang dengan siklus rilis sendiri, atau (c) ada lebih dari satu tim. Rekomendasi: **jalankan strangler fig tahap 0-2** (gateway, AI, Notifikasi) lebih dulu karena biaya kecil dan manfaat jelas; tunda pemecahan Pesanan/Pembayaran sampai angka beban nyata membenarkannya. Kesimpulan ini konsisten dengan MOD Bab 7: kematangan organisasi menentukan keberhasilan lebih daripada pilihan teknologi.
