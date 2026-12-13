# ADR-003: Saga dengan orkestrasi di layanan Pesanan
Status: Diterima · Pemilik: Anggota A

**Konteks.** Alur pesanan -> stok -> bayar -> konfirmasi butuh kompensasi bila gagal (MOD 5.2).

**Keputusan.** Pesanan menjadi orkestrator tunggal; langkah dan hasilnya dicatat di tabel saga_steps; kompensasi (release stok, refund) idempoten; kompensasi yang gagal -> status COMPENSATION_PENDING dan diselesaikan rekonsiliasi latar belakang.

**Alternatif yang ditolak.** Koreografi murni via event (alur tersebar, sulit di-debug untuk tim 3 orang); 2PC (tidak tersedia/tidak diinginkan lintas layanan).

**Konsekuensi.** Alur mudah dibaca dan diaudit; Pesanan menjadi titik koordinasi (risiko pengetahuan terpusat, R-03). Pembayaran yang tak terjangkau menghasilkan hasil tak pasti, jadi stok dilepas dan refund ditunda, bukan dianggap batal bersih.
