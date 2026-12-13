# ADR-007: Pustaka bersama platform_kit hanya untuk urusan lintas-layanan
Status: Diterima · Pemilik: Anggota A

**Konteks.** Log JSON, trace id, retry, breaker, event bus identik di semua layanan; menyalinnya 6 kali rawan beda perilaku.

**Keputusan.** libs/platform_kit berisi hanya infrastruktur (tanpa model/aturan bisnis); disalin ke image saat build. Perubahan pustaka diuji sendiri dan memicu CI semua layanan.

**Alternatif yang ditolak.** Salin kode per layanan (inkonsisten); sidecar/service mesh (di luar cakupan).

**Konsekuensi.** Risiko distributed monolith lewat pustaka bersama: perubahan breaking memaksa rilis serempak -> dijaga dengan versi dan tes. Bug retry POST ditemukan dan diperbaiki sekali di sini untuk semua layanan.
