"""Event bus: Redis Streams (produksi/compose) dan in-memory (tes)."""
import json
import threading
import time
import uuid
from datetime import datetime, timezone

STREAM = "ketring.events"
GROUP_DEFAULT = "notification"


def make_event(event_type: str, data: dict, trace_id: str | None = None, version: int = 1) -> dict:
    return {
        "event_id": uuid.uuid4().hex,
        "type": event_type,
        "version": version,
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "trace_id": trace_id,
        "data": data,
    }


class InMemoryBus:
    def __init__(self):
        self._events: list[dict] = []
        self._lock = threading.Lock()

    def publish(self, event: dict):
        with self._lock:
            self._events.append(event)

    def drain(self, max_items=100):
        with self._lock:
            out, self._events = self._events[:max_items], self._events[max_items:]
        return [(str(i), e) for i, e in enumerate(out)]

    def ack(self, _msg_id):
        pass

    @property
    def published(self):
        return list(self._events)


class RedisStreamBus:
    def __init__(self, client, stream=STREAM, group=GROUP_DEFAULT, consumer="c1"):
        self.r = client
        self.stream = stream
        self.group = group
        self.consumer = consumer

    def publish(self, event: dict):
        self.r.xadd(self.stream, {"payload": json.dumps(event)})

    def ensure_group(self):
        try:
            self.r.xgroup_create(self.stream, self.group, id="0", mkstream=True)
        except Exception as exc:  # BUSYGROUP = sudah ada
            if "BUSYGROUP" not in str(exc):
                raise

    def drain(self, max_items=50, block_ms=1000):
        res = self.r.xreadgroup(
            self.group, self.consumer, {self.stream: ">"}, count=max_items, block=block_ms
        )
        out = []
        for _stream, msgs in res or []:
            for msg_id, fields in msgs:
                raw = fields.get("payload") or fields.get(b"payload")
                if isinstance(raw, bytes):
                    raw = raw.decode()
                out.append((msg_id, json.loads(raw)))
        return out

    def ack(self, msg_id):
        self.r.xack(self.stream, self.group, msg_id)


def build_bus(redis_url: str | None, **kw):
    if not redis_url:
        return InMemoryBus()
    import redis

    client = redis.Redis.from_url(redis_url, decode_responses=True)
    return RedisStreamBus(client, **kw)


def consume_forever(bus, handler, stop: threading.Event, log=None):
    """Loop konsumen at-least-once: ack hanya setelah handler berhasil."""
    if hasattr(bus, "ensure_group"):
        while not stop.is_set():
            try:
                bus.ensure_group()
                break
            except Exception:
                time.sleep(1)
    while not stop.is_set():
        try:
            for msg_id, event in bus.drain():
                try:
                    handler(event)
                    bus.ack(msg_id)
                except Exception as exc:  # pesan tidak di-ack -> dicoba lagi
                    if log:
                        log.error(f"handler gagal: {exc}")
            if isinstance(bus, InMemoryBus):
                time.sleep(0.2)
        except Exception as exc:
            if log:
                log.error(f"konsumsi gagal: {exc}")
            time.sleep(1)
