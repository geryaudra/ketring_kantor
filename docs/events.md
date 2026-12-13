# Kontrak event (Redis Stream `ketring.events`, grup konsumen `notification`)

Amplop (versi 1): `{event_id, type, version, occurred_at, trace_id, data}`.
Pengiriman **at-least-once** (outbox + ack setelah sukses) -> konsumen wajib idempoten (Notifikasi memakai `dedupe_key = event_id`).
Konsumen memakai pola *tolerant reader*: abaikan tipe/field asing, jangan gagal karena field opsional.

| type | Dipublikasikan saat | `data` |
|---|---|---|
| `order.confirmed` | Saga selesai sukses | `order_id, user_id, company_name, delivery_address, week_start, total_amount, lines[{date, menu_id, menu_name, qty, time_slot}]` |
| `order.cancelled` | Pembayaran gagal/tak tersedia atau dibatalkan pelanggan | `order_id, user_id, reason, refund?` |
| `order.rejected` | Stok tidak cukup saat reservasi | `order_id, user_id, reason` |
| `payment.failed` | Pembayaran ditolak | `order_id, user_id, reason` |

Aturan evolusi: menambah field opsional = tetap `version: 1`; mengubah/menghapus field = `version: 2` dan publikasi ganda selama satu masa transisi.
