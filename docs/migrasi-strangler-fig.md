# Rencana migrasi bertahap (strangler fig)

| Tahap | Aksi | Rute di gateway | Kriteria selesai | Rollback |
|---|---|---|---|---|
| 0 | Pasang gateway di depan monolit; semua rute -> monolit | `/* -> monolit` | latensi gateway < 10 ms tambahan | matikan gateway |
| 1 | Ekstrak **Rekomendasi AI** (paling terisolasi, tanpa data tulis) | `/recommendations -> AI` | hasil setara/lebih baik; fallback jalan | rute kembali ke monolit |
| 2 | Ekstrak **Notifikasi** (asinkron, risiko rendah) | event ke Redis Stream | semua event tercatat, tanpa duplikat | monolit kirim langsung |
| 3 | Ekstrak **Katalog** + kuota | `/menus,/availability -> Katalog` | data menu dimigrasi, kuota konsisten | rute kembali |
| 4 | Ekstrak **Pembayaran** | via Saga | refund & idempotensi terbukti | feature flag |
| 5 | **Pesanan** terakhir (inti, paling berisiko) | `/orders -> Pesanan` | Saga lulus uji chaos | strangler dibalik |
Urutan memakai prinsip: mulai dari yang paling terpisah & berisiko rendah, simpan inti bisnis untuk akhir (REF1 Bab 2).
