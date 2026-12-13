# ADR-002: Satu basis data per layanan (SQLite untuk prototipe)
Status: Diterima · Pemilik: Anggota A

**Konteks.** MOD 5.2: satu pemilik per data, tanpa kueri lintas DB.

**Keputusan.** Tiap layanan memakai berkas SQLite sendiri pada volume sendiri; koneksi per-thread, mode WAL; reservasi stok atomik dengan BEGIN IMMEDIATE.

**Alternatif yang ditolak.** PostgreSQL per layanan (lebih nyata, tetapi menambah 4 kontainer dan waktu setup untuk 21 hari); satu DB dengan skema terpisah (melanggar isolasi data).

**Konsekuensi.** Mudah dijalankan satu perintah dan diuji. SQLite hanya satu penulis pada satu waktu -> bukan untuk produksi beban tinggi; jalur naik ke PostgreSQL per layanan (ganti lapisan akses, skema tetap). Ditemukan bug koneksi bersama antar-thread saat uji paralel (lihat storytelling).
