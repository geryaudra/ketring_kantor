# ADR-006: Rekomendasi statistik ringan, model berkas JSON berversi, layanan stateless
Status: Diterima · Pemilik: Anggota A

**Konteks.** Syarat 12: layanan AI sederhana, terpisah, dengan keterbatasan dijelaskan.

**Keputusan.** Popularitas + item-based collaborative filtering (kosinus) + popularitas per hari + penalti pengulangan untuk rencana 5 hari. Model JSON (versi, metode, hash data, jumlah baris) dimuat saat start. Riwayat pengguna dikirim gateway per permintaan, AI tidak menyimpan data pribadi. Keterbatasan dikembalikan di setiap respons.

**Alternatif yang ditolak.** scikit-learn/embedding (berlebihan untuk 12 menu dan tanpa data nyata); LLM (biaya, latensi, sulit diuji deterministik).

**Konsekuensi.** Dilatih pada data sintetis -> belum valid untuk pelanggan nyata. Bobot awal terlalu menonjolkan popularitas; diperbaiki setelah evaluasi kualitatif (lihat storytelling). Bila AI mati, gateway memakai rotasi menu (fallback).
