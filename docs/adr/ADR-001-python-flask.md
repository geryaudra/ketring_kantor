# ADR-001: Python + Flask + gunicorn (1 worker, banyak thread)
Status: Diterima · Pemilik: Anggota A

**Konteks.** Wajib Python (REF2). Kelompok sudah mengenal Flask; kelas memakai edisi 1 (Flask).

**Keputusan.** Setiap layanan Flask 3 dijalankan gunicorn dengan 1 worker dan 8 thread.

**Alternatif yang ditolak.** Quart/asyncio (kurva belajar, belum diajarkan di kelas); multi-worker (breaker per worker tidak konsisten).

**Konsekuensi.** State circuit breaker dan konsumen event konsisten dalam satu proses; skala horizontal dilakukan dengan menambah replika, bukan worker. Throughput per layanan terbatas (terukur di evaluasi).
