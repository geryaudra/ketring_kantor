# Bab 3 (draf): Pemodelan layanan (DDD ringan)

## Ubiquitous Language
*Paket mingguan*, *hari kerja*, *slot antar*, *kuota harian*, *reservasi stok*, *pesanan*, *kompensasi*, *rekap dapur*.

## Bounded context & context map
```mermaid
flowchart LR
  KAT[Katalog<br/>Menu, Kuota] -- Customer/Supplier --> PES[Pesanan & Jadwal]
  PES -- Customer/Supplier --> PAY[Pembayaran]
  PES -. Published Language: event .-> NOT[Notifikasi<br/>Conformist]
  GW[Gateway BFF] -- Anti-Corruption Layer --> KAT & PES & NOT
  GW -- ACL --> AI[Rekomendasi]
```
| Layanan | Tanggung jawab | Data | Event Storming (peristiwa utama) |
|---|---|---|---|
| Katalog | menu, harga, kuota, reservasi | catalog.db | StokDireservasi, StokDilepas |
| Pesanan | validasi jadwal 5 hari, Saga | order.db | PesananDibuat, PesananDikonfirmasi, PesananDibatalkan |
| Pembayaran | tagih & refund (simulasi) | payment.db | PembayaranBerhasil, PembayaranGagal, DanaDikembalikan |
| Notifikasi | kirim pemberitahuan & pengingat | notification.db | NotifikasiTerkirim |
| Rekomendasi AI | peringkat menu, rencana 5 hari | model JSON | - |
| Gateway | auth, routing, komposit | - | - |

## Uji tiga tanda batas layanan yang salah (MOD 5.1/6.4)
1. *Perubahan satu fitur memaksa rilis banyak layanan?* Tidak: aturan jadwal hanya di Pesanan; harga hanya di Katalog.
2. *Layanan saling menunggu secara sinkron berantai?* Hanya Pesanan -> Katalog/Pembayaran (orkestrasi tunggal, ber-timeout); Notifikasi sepenuhnya asinkron.
3. *Dua layanan berbagi tabel/DB?* Tidak: tiap layanan punya berkas DB & volume sendiri.
Risiko tersisa: Pesanan terikat erat ke Katalog (quote+reserve) -> dicatat R-03.
