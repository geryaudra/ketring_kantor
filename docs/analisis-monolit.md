# Bab 2 (draf): Analisis konteks & keputusan pemecahan monolit

**Skenario.** UMKM ketring kantor menerima langganan makan siang mingguan (Senin-Jumat) dari beberapa kantor. Satu aplikasi + satu DB melayani katalog, pesanan, pembayaran, dan notifikasi.

## Titik patah monolit
| Tanda (MOD 2.4) | Gejala pada skenario | Bukti/ukuran yang harus dicatat kelompok | Berat |
|---|---|---|---|
| Konflik kode / rilis bertabrakan | Tim katalog (menu mingguan) dan tim pesanan (aturan jadwal) mengubah modul yang sama | jumlah konflik merge per minggu | Tinggi |
| Skala per modul | Lonjakan 10:00-11:00 (kantor menutup pesanan H-1) membebani Pesanan+Katalog, Notifikasi tidak | latensi p95 saat jam puncak | Tinggi |
| Risiko deployment | Memperbaiki typo template notifikasi = redeploy seluruh sistem termasuk pembayaran | frekuensi rilis & rollback | Sedang |
| Waktu build | Seluruh tes dijalankan untuk perubahan kecil | durasi pipeline | Sedang (kecil di prototipe) |
| Keseragaman teknologi | Fitur rekomendasi AI butuh pustaka/lingkungan berbeda dari aplikasi web | ukuran image, dependensi | Sedang |

## Keputusan
**Layak dipecah, secara bertahap dan terbatas (6 komponen, bukan puluhan).** Alasan: ada alasan skala dan rilis yang nyata, batas domain jelas (katalog / pesanan / pembayaran), dan AI memang butuh isolasi. Peringatan MOD 6.6: jangan memecah terlalu dini; karena itu **Pembayaran dan Notifikasi dipertahankan kecil/sederhana**, dan modul yang sering berubah bersama (Pesanan + aturan jadwal) tidak dipecah lagi. Jika organisasi hanya 1-2 pengembang dan beban rendah, modular monolith adalah alternatif yang sah (lihat `evaluasi-kritis.md`).
