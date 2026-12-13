# Versi API & kebijakan deprecation
- Publik: `/api/v1/...` di gateway. Internal: `/v1/...` per layanan.
- Perubahan kompatibel (field respons baru, parameter opsional) tidak menaikkan versi; konsumen memakai *tolerant reader*.
- Perubahan tidak kompatibel -> `/v2` berdampingan dengan `/v1`; `/v1` diberi header `Deprecation` + tanggal `Sunset` minimal satu rilis kemudian.
- `openapi.yaml` adalah sumber kebenaran; tes `test_kontrak_openapi_sesuai_rute` di tiap layanan gagal bila rute di kode dan di dokumen berbeda.
- Kontrak yang dipakai konsumen (consumer-driven): tes `services/order/tests` memverifikasi bentuk respons Katalog/Pembayaran yang dibutuhkan Pesanan, dan tes gateway memverifikasi bentuk respons Pesanan/AI/Notifikasi yang dibutuhkan endpoint komposit.
