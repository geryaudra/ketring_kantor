# Digital storytelling (naskah untuk Steller/Sway) - 10 slide

Empat komponen narasi (MOD 4.3): tokoh, konteks jujur, titik keputusan + alternatif ditolak, metrik spesifik. Slide 7-8 memakai kegagalan **yang benar-benar terjadi** saat pengerjaan.

1. **Tokoh** - Bu Sari, pemilik ketring UMKM; Budi, staf HR di kantor langganan yang memesan makan siang 5 hari untuk 40 orang.
2. **Konteks jujur** - satu aplikasi, satu DB; rilis bertabrakan; lonjakan saat kantor menutup pesanan H-1. (Isi dengan data nyata kelompok: jumlah konflik/rilis.)
3. **Keputusan 1: pecah atau tidak?** - dipecah bertahap (strangler fig); alternatif ditolak: tetap monolit, modular monolith (ADR/analisis).
4. **Keputusan 2: batas layanan** - Katalog, Pesanan, Pembayaran, Notifikasi, AI, Gateway; alternatif ditolak: memecah Pesanan lagi.
5. **Keputusan 3: Saga orkestrasi + outbox** - alternatif ditolak: koreografi murni, 2PC.
6. **Hasil: demo 3 skenario** - sukses, pembayaran gagal (stok kembali), satu layanan mati.
7. **Kegagalan 1 (nyata)**: uji paralel menemukan dua pelanggan bisa memesan stok yang sama karena koneksi SQLite dipakai bersama antar-thread -> koneksi per-thread + tes oversell paralel.
8. **Kegagalan 2 (nyata)**: uji chaos mengungkap gateway me-retry `POST /orders` (risiko pesanan ganda) dan membuang isi respons 503. Diperbaiki + tes regresi. Juga: rekomendasi awal menawarkan Geprek ke pecinta sayur (bobot popularitas terlalu besar).
9. **Metrik**: 73 tes unit + 11 E2E; cakupan 84-95%; GET menu p95 46 ms, dashboard p95 143 ms, saga p95 380 ms (p99 835 ms); 0% galat pada 800 permintaan; pemulihan otomatis refund setelah Pembayaran hidup kembali.
10. **Pelajaran** - kompleksitas berpindah, tidak hilang (MOD 6.1); kematangan tim lebih menentukan daripada teknologi (MOD Bab 7). Rekomendasi: jalankan tahap 0-2 migrasi dulu.
