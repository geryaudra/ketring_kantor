# ADR-004: HTTP sinkron untuk perintah & kueri; Redis Streams + transactional outbox untuk event
Status: Diterima · Pemilik: Anggota A

**Konteks.** Pesanan butuh jawaban langsung dari Katalog/Pembayaran; Notifikasi tidak boleh menahan pesanan (MOD 5.7).

**Keputusan.** Sinkron: quote/reserve/release/charge/refund (idempoten, ber-timeout, retry+backoff, circuit breaker). Asinkron: event ditulis ke tabel outbox dalam transaksi yang sama dengan perubahan status, lalu relay mem-publish ke Redis Stream; konsumen ack setelah sukses (at-least-once) dan idempoten.

**Alternatif yang ditolak.** RabbitMQ (fitur lebih kaya, tetapi satu komponen berat lagi); publish langsung tanpa outbox (event bisa hilang bila broker mati saat commit).

**Konsekuensi.** Notifikasi mati tidak menggagalkan pesanan, dan event terkirim setelah pulih (terbukti di uji chaos). Konsekuensi: eventual consistency; duplikasi event mungkin terjadi.
