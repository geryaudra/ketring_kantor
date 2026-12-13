# ADR-005: API Gateway sebagai BFF dengan JWT; token internal antar layanan
Status: Diterima · Pemilik: Anggota A

**Konteks.** MOD 3.4 (BFF), 5.5 (zero-trust, least privilege). Klien kantor butuh satu pintu dan respons gabungan.

**Keputusan.** Gateway satu-satunya yang terbuka; verifikasi JWT HS256; identitas diteruskan sebagai X-User-Id dari token (header klien diabaikan); layanan internal menolak permintaan tanpa X-Internal-Token; jaringan backend internal. Gateway tanpa data bisnis, tanpa logika orkestrasi bisnis (menghindari ESB terlalu pintar).

**Alternatif yang ditolak.** Setiap layanan memverifikasi JWT sendiri (menyebar logika auth); service mesh (di luar cakupan).

**Konsekuensi.** Titik tunggal masuk -> perlu replika di produksi. Rahasia bersama (JWT_SECRET, INTERNAL_TOKEN) harus dirotasi; mTLS/asymmetrik JWT adalah langkah lanjut.
