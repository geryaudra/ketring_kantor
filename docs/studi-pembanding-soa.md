# Studi pembanding SOA / web service vs microservices (Hari 5-6)

> **Catatan verifikasi:** isi tabel berasal dari pengetahuan umum tentang produk-produk ini. Sebelum dikumpulkan, setiap anggota wajib memeriksa dokumentasi resmi masing-masing dan menambahkan tautan serta tanggal akses di kolom Sumber.

| Aspek | Salesforce API (SOA/web service) | PayPal API (SOAP lama -> REST) | Netflix (microservices) | Ketring Kantor |
|---|---|---|---|---|
| Gaya | SOAP + WSDL dan REST berdampingan | SOAP/NVP lama, kini REST | Ratusan layanan kecil di cloud (MOD 3.5) | 6 komponen, REST + event |
| Kontrak | WSDL (ketat, dihasilkan mesin) | WSDL lama; kini OpenAPI/dokumen REST | Kontrak per layanan, tim pemilik | OpenAPI per layanan + skema event |
| Integrasi | Konsumen memanggil layanan terpusat | Aplikasi pedagang memanggil API pusat | Gateway + layanan, komunikasi sinkron & asinkron | Gateway BFF + Saga + Redis Stream |
| Data | Platform terpusat | Terpusat | Per layanan | Per layanan |
| Deploy | Rilis platform terjadwal | Rilis terjadwal | Mandiri per layanan, sangat sering | Mandiri per layanan (compose) |
| Sumber | _isi tautan_ | _isi tautan_ | _isi tautan_ | repositori ini |

## Refleksi: mengapa ESB yang terlalu pintar menjadi bottleneck (smart pipe syndrome, MOD 2.3)
Bila ESB memuat transformasi data, aturan bisnis, orkestrasi, dan keamanan untuk semua layanan, setiap perubahan bisnis menyentuh ESB; ia menjadi titik kegagalan dan antrean perubahan tunggal yang dimiliki satu tim, persis kebalikan dari tujuan layanan yang otonom. **Gateway proyek ini sengaja "bodoh":** hanya autentikasi, perutean, dan komposisi baca (dashboard/saran menu) yang bersifat presentasi; **aturan bisnis dan orkestrasi Saga ada di layanan Pesanan**, bukan di gateway; gateway tidak menyimpan data bisnis, dan bagian komposit yang gagal terdegradasi tanpa menjatuhkan seluruh respons ("smart endpoints, dumb pipes").

## Bonus SOAP (opsional, belum dikerjakan)
Adaptor SOAP+WSDL untuk satu layanan (usulan: Pembayaran sebagai adaptor ke "bank" simulasi) dapat ditambahkan tanpa mengubah Pesanan, cukup menambah adaptor di sisi Pembayaran.
