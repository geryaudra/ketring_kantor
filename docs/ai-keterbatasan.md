# Layanan AI: cara kerja & keterbatasan
**Metode.** Skor = 0,25 x popularitas + 0,75 x kemiripan kosinus antar-item (vektor jumlah pesanan per pengguna), dinormalkan antar-kandidat; menu yang baru dipesan dikurangi 0,15; rencana 5 hari mengurangi 1,0 untuk menu berulang dan 0,3 untuk kategori sama berturut-turut, dicampur popularitas per hari.
**Model.** `services/recommendation/models/recommender-v1.json` (versi, metode, jumlah baris/pengguna, SHA-256 data). Latih ulang: `python train/generate_data.py && python train/train.py v2`, lalu ubah `MODEL_PATH`.
**Keterbatasan** (juga dikembalikan di setiap respons API):
1. Data pelatihan **sintetis** (80 pengguna x 8 minggu, 2.452 baris): tidak mencerminkan perilaku nyata; belum ada metrik akurasi/online.
2. Hanya ID menu + tag dari klien; tidak memahami alergi/diet. Pantangan wajib memakai `exclude_tags`.
3. Cold start: tanpa riwayat = urutan popularitas; menu baru bernilai netral.
4. Tidak belajar daring; hanya berubah saat dirilis model baru.
5. Tidak menyimpan data pribadi; riwayat dikirim per permintaan oleh gateway.
**Evaluasi yang dilakukan:** tes perilaku (selera sehat -> menu sayur di dua teratas; selera pedas -> ayam di puncak; filter vegetarian; tidak ada menu berulang bila kandidat cukup). Perbaikan nyata: bobot popularitas awal 0,4 membuat pecinta sayur ditawari Geprek; co-occurrence per minggu terlalu lemah -> diganti item-based CF per pengguna.
