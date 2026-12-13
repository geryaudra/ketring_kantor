# Arsitektur Ketring Kantor

## 1. Monolit awal (kondisi "sebelum")
Platform pesan-antar UMKM ketring untuk pekerja kantoran berupa satu aplikasi dan satu basis data.

```mermaid
flowchart LR
  U[Karyawan / Admin UMKM] --> M
  subgraph M[Aplikasi monolit]
    A[Modul Katalog & Kuota] --- B[Modul Pesanan & Jadwal]
    B --- C[Modul Pembayaran]
    B --- D[Modul Notifikasi]
  end
  M --> DB[(Satu basis data)]
```

## 2. Arsitektur target (microservices)
```mermaid
flowchart LR
  U[Karyawan / Admin UMKM] -->|HTTPS + JWT| GW[API Gateway / BFF]
  GW --> CAT[Katalog<br/>menu, harga, kuota, reservasi]
  GW --> ORD[Pesanan<br/>jadwal 5 hari + Saga]
  GW --> NOT[Notifikasi]
  GW --> AI[Rekomendasi AI<br/>model JSON berversi]
  ORD -->|sinkron: quote, reserve, release| CAT
  ORD -->|sinkron: charge, refund| PAY[Pembayaran simulasi]
  ORD -.->|outbox -> Redis Stream<br/>order.* payment.failed| BUS[(Redis Streams)]
  BUS -.-> NOT
  CAT --- DBC[(catalog.db)]
  ORD --- DBO[(order.db)]
  PAY --- DBP[(payment.db)]
  NOT --- DBN[(notification.db)]
  AI --- MDL[/recommender-v1.json/]
```
Hanya gateway yang dipublikasikan ke host; jaringan `backend` bersifat internal, dan setiap layanan memeriksa `X-Internal-Token`.

## 3. Saga pemesanan (orkestrasi di layanan Pesanan)
```mermaid
sequenceDiagram
  participant C as Klien
  participant G as Gateway
  participant O as Pesanan
  participant K as Katalog
  participant P as Pembayaran
  participant B as Redis Stream
  C->>G: POST /api/v1/orders (JWT)
  G->>O: POST /v1/orders (X-User-Id dari token)
  O->>K: quote (harga resmi + cek stok)
  O->>O: simpan PENDING (transaksi lokal)
  O->>K: reserve stok (idempoten per order_id)
  alt stok kurang
    K-->>O: 409
    O->>O: status REJECTED
  else stok ok
    O->>P: charge (idempoten per order_id)
    alt pembayaran gagal (402)
      P-->>O: FAILED
      O->>K: release stok (COMPENSATING TRANSACTION)
      O->>O: CANCELLED + outbox(payment.failed, order.cancelled)
      O-->>G: 402
    else pembayaran tak terjangkau
      O->>K: release stok
      O->>P: refund (gagal -> COMPENSATION_PENDING, direkonsiliasi)
    else sukses
      O->>O: CONFIRMED + outbox(order.confirmed) satu transaksi
      O-->>G: 201
    end
  end
  O-)B: relay outbox -> publish
  B-)Notifikasi: konsumsi, ack, simpan jadwal + kirim
```

## 4. Aturan penjadwalan 5 hari kerja
- Pesanan = satu pelanggan, satu minggu (Senin-Jumat), 1-15 baris `(tanggal, menu, qty, slot)`.
- Tanggal wajib Senin-Jumat, semua dalam minggu yang sama, minimal H-1 dari hari ini.
- Slot antar: 11:30-12:00, 12:00-12:30, 12:30-13:00.
- Paket penuh (kelima hari terisi) diskon 5%; harga selalu dari Katalog (bukan dari klien).
- Pembatalan boleh sampai H-1 sebelum pengantaran pertama; refund penuh + stok dilepas.
- Kuota per menu per tanggal dihitung dari reservasi aktif; reservasi atomik (`BEGIN IMMEDIATE`) sehingga tidak oversell (diuji paralel).

## 5. Pemetaan 12 syarat teknis wajib
| # | Syarat | Wujud di repositori |
|---|---|---|
| 1 | Python + Flask | Semua layanan Flask 3 + gunicorn |
| 2 | Data milik sendiri, tanpa kueri lintas DB | `catalog.db`, `order.db`, `payment.db`, `notification.db` terpisah (volume terpisah); model AI = berkas |
| 3 | OpenAPI berversi | `services/*/openapi.yaml`, prefix `/v1`; tes kontrak mencocokkan OpenAPI dengan rute kode |
| 4 | Sinkron + asinkron | HTTP (quote/reserve/charge) + Redis Streams (`order.*`) dengan transactional outbox |
| 5 | Saga + kompensasi | `services/order` (`compensate`, `reconcile`), diuji unit dan E2E |
| 6 | Endpoint komposit | `GET /api/v1/dashboard`, `GET /api/v1/weekly-plan/suggest` |
| 7 | Token di gateway, tanpa kredensial di kode | JWT HS256; rahasia dan hash user dari environment; tes menolak start tanpa `JWT_SECRET` |
| 8 | Timeout, retry+backoff, circuit breaker | `platform_kit.resilience.ServiceClient` + `CircuitBreaker` |
| 9 | Log JSON, trace id, /health | `platform_kit.logging_utils`; `X-Trace-Id` diteruskan; juga `/metrics` |
| 10 | Tes otomatis + CI | 73 tes unit + 11 E2E; `.github/workflows/ci.yml` |
| 11 | Satu perintah compose | `docker compose up --build` |
| 12 | Layanan AI terpisah | `services/recommendation`, model berversi, keterbatasan dikembalikan di tiap respons |
