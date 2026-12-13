# Register risiko (awal Hari 7 -> final Hari 17)
Skala: Probabilitas (R/S/T) x Dampak (R/S/T). Kolom "Temuan nyata" diisi dari pengerjaan.

| ID | Kelompok (MOD 6) | Risiko pada skenario | Tingkat | Mitigasi | Temuan nyata (pengerjaan) |
|---|---|---|---|---|---|
| R-01 | 6.1 Kompleksitas | 1 aplikasi menjadi 6 komponen + broker; beban operasional naik | T | compose satu perintah, log JSON, /health, /metrics, Makefile | Menjalankan sistem butuh 7 kontainer; bug muncul di antar-layanan, bukan di dalam layanan (retry POST, race stop-proses) |
| R-02 | 6.2 Latensi & kegagalan parsial | Latensi bertambah per hop; satu layanan lambat menahan pesanan | T | timeout 2 dtk, retry+backoff, circuit breaker, fallback | POST /orders p95 380 ms vs GET menu p95 46 ms (lihat evaluasi); breaker terbukti membuka dan menolak cepat |
| R-03 | 6.4 Distributed monolith | Pesanan terlalu bergantung ke Katalog (quote+reserve) dan menjadi orkestrator terpusat | S | batas domain jelas, kontrak berversi, Notifikasi asinkron | Pesanan 503 bila Katalog mati: ketergantungan sinkron disengaja & didokumentasikan |
| R-04 | 6.3 Konsistensi data | Stok dan pembayaran tidak atomik | T | Saga, idempotensi, outbox, rekonsiliasi | Kasus Pembayaran mati: stok dilepas, refund tertunda lalu pulih otomatis (E2E) |
| R-05 | 6.5 Kompetensi | 3 anggota, pengalaman microservices terbatas | S | pembagian peran A/B/C, review PR silang, semua menjelaskan semua | Perlu pelatihan: idempotensi, outbox, breaker |
| R-06 | 6.6 Over-engineering | Skala UMKM mungkin tidak perlu microservices | T | strangler fig bertahap; evaluasi jujur; modular monolith sebagai alternatif | Lihat `evaluasi-kritis.md` |
| R-07 | Keamanan | JWT rahasia bersama; tanpa rate-limit login; akun dari env | S | env/secret, PBKDF2 + salt, token kedaluwarsa, ukuran body dibatasi | Belum ada rate limiting/rotasi kunci: dicatat sebagai utang |
| R-08 | Data | SQLite satu-penulis, bukan untuk produksi | S | jalur ke PostgreSQL per layanan | Uji paralel mengungkap bug koneksi bersama (diperbaiki) |
| R-09 | AI | Model dilatih data sintetis; rekomendasi bias popularitas | S | keterbatasan di setiap respons, fallback rotasi, filter pantangan wajib | Bobot popularitas awal terlalu dominan; diperbaiki |
