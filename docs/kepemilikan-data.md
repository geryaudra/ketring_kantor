# Peta aplikasi & kepemilikan data (Hari 3)

| Data | Pemilik (satu-satunya penulis) | Pembaca (lewat API/event, bukan DB) | Penyimpanan |
|---|---|---|---|
| Menu, harga, kuota harian | Katalog | Pesanan (quote), Gateway | `catalog.db: menus` |
| Reservasi stok per (order, tanggal, menu) | Katalog | - | `catalog.db: reservations` |
| Pesanan, baris jadwal 5 hari, jejak Saga, outbox | Pesanan | Gateway, Notifikasi (via event) | `order.db` |
| Pembayaran & refund | Pembayaran | Pesanan (via API) | `payment.db` |
| Notifikasi & salinan jadwal pengantaran (untuk pengingat) | Notifikasi | Gateway | `notification.db` |
| Model rekomendasi | Rekomendasi AI | Gateway | `models/recommender-v1.json` (berversi) |
| Akun & hash kata sandi | Gateway (dari environment) | - | tidak ada DB (lihat risiko R-07) |

Catatan: nama menu disalin (*snapshot*) ke `order_lines` agar riwayat pesanan tidak berubah bila menu diganti; ini duplikasi disengaja, bukan kueri lintas DB.
Riwayat pesanan untuk AI **tidak** disimpan di layanan AI; Gateway mengirimnya per permintaan (AI stateless, tanpa data pribadi).
