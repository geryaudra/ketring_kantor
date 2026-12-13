# ADR-008: Domain: ketring UMKM untuk pekerja kantoran dengan jadwal 5 hari kerja
Status: Diterima · Pemilik: Anggota A

**Konteks.** Penugasan mengizinkan domain usulan sendiri; skenario kampus diganti agar jadwal berulang Senin-Jumat menjadi fitur utama.

**Keputusan.** Entitas inti: pesanan mingguan dengan baris per tanggal kerja, slot antar, kuota harian per menu, paket penuh 5 hari berdiskon.

**Alternatif yang ditolak.** Domain kampus bawaan (tidak ada jadwal berulang).

**Konsekuensi.** Kebutuhan penjadwalan memunculkan aturan nyata (hari kerja, satu minggu, H-1, pembatalan) dan alasan skala (puncak penutupan pesanan). Layanan minimal tetap terpenuhi (Katalog, Pesanan, Pembayaran, Notifikasi, AI, Gateway).
