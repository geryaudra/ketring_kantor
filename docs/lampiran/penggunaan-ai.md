# Pernyataan penggunaan alat AI
Kerangka awal repositori ini (kode layanan, tes, dokumen desain) disusun dengan bantuan asisten AI (Claude, Anthropic) atas permintaan anggota kelompok. **Anggota bertanggung jawab penuh atas isi yang dikumpulkan.**

| Bagian | Dibantu AI | Cara verifikasi | Penanggung jawab |
|---|---|---|---|
| Kode 6 layanan + platform_kit | penyusunan awal | 73 tes unit, 11 E2E dijalankan nyata; `ruff`; pembacaan kode/PR silang | _isi_ |
| Angka latensi di evaluasi | skrip `scripts/loadtest.py` | dijalankan di sandbox; **wajib diulang di compose** | _isi_ |
| Dokumen desain/ADR/risiko | draf | ditinjau & diubah sesuai keputusan kelompok | _isi_ |
| Studi pembanding SOA | kerangka | **wajib** diverifikasi ke dokumentasi resmi + tautan | _isi_ |

Hal yang belum diverifikasi di lingkungan pembuatan: `docker compose up` dan CI GitHub Actions (Docker tidak tersedia di sana); sistem dijalankan sebagai proses lokal dengan `scripts/dev.py` dan Redis tiruan.
