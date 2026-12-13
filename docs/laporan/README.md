# Peta laporan PDF (sistematika wajib) -> sumber di repositori
Laporan akhir dirakit dari dokumen berikut (ekspor ke PDF dengan pandoc atau salin ke Word):

| Bab | Sumber |
|---|---|
| 1 Pendahuluan & rangkuman konsep | **tulis sendiri 1-2 halaman** (REF1 Bab 1, MOD 1.1-1.2); konteks domain: `../adr/ADR-008-domain-ketring.md` |
| 2 Analisis konteks & monolit awal | `../analisis-monolit.md`, diagram monolit di `../arsitektur.md`, `../kepemilikan-data.md` |
| 3 Pemodelan layanan & keputusan arsitektur | `../pemodelan-layanan.md`, `../adr/`, `../migrasi-strangler-fig.md` |
| 4 Rancangan integrasi, kontrak, studi SOA | `../arsitektur.md` (Saga), `../events.md`, `../api-versioning.md`, `services/*/openapi.yaml`, `../studi-pembanding-soa.md` |
| 5 Implementasi | `../../README.md` (pemetaan 12 syarat), `../ai-keterbatasan.md`, hasil tes/cakupan (`make cov`) |
| 6 Evaluasi kritis & risiko | `../evaluasi-kritis.md`, `../uji-ketahanan.md`, `../register-risiko.md` |
| 7 Kesimpulan | **tulis sendiri**: kematangan organisasi & pemahaman trade-off lebih menentukan daripada teknologi (MOD Bab 7) |
| Lampiran | ADR, register risiko, `../lampiran/` |
