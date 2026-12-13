"""Timeout, retry dengan exponential backoff + jitter, dan circuit breaker."""
import random
import threading
import time

import requests
from flask import g, has_request_context

from .logging_utils import TRACE_HEADER


class CircuitOpenError(Exception):
    """Sirkuit terbuka: panggilan ditolak cepat (fail fast)."""


class ServiceUnavailable(Exception):
    """Layanan tujuan gagal secara teknis (timeout, 5xx, tidak terjangkau)."""


class CircuitBreaker:
    CLOSED, OPEN, HALF_OPEN = "closed", "open", "half_open"

    def __init__(self, name, failure_threshold=5, reset_timeout=10.0, clock=time.monotonic):
        self.name = name
        self.failure_threshold = failure_threshold
        self.reset_timeout = reset_timeout
        self._clock = clock
        self._lock = threading.Lock()
        self._failures = 0
        self._opened_at = 0.0
        self._state = self.CLOSED

    @property
    def state(self):
        with self._lock:
            if self._state == self.OPEN and self._clock() - self._opened_at >= self.reset_timeout:
                self._state = self.HALF_OPEN
            return self._state

    def allow(self) -> bool:
        return self.state != self.OPEN

    def record_success(self):
        with self._lock:
            self._failures = 0
            self._state = self.CLOSED

    def record_failure(self):
        with self._lock:
            self._failures += 1
            if self._state == self.HALF_OPEN or self._failures >= self.failure_threshold:
                self._state = self.OPEN
                self._opened_at = self._clock()


class ServiceClient:
    """Klien HTTP ke layanan lain.

    - timeout per permintaan
    - retry (hanya galat teknis: timeout/koneksi/5xx) dengan exponential backoff + jitter
    - circuit breaker per layanan tujuan
    - meneruskan trace id dan token internal
    Status 4xx dikembalikan apa adanya (galat bisnis, tidak di-retry).
    """

    def __init__(
        self,
        name,
        base_url,
        internal_token=None,
        timeout=2.0,
        retries=2,
        backoff_base=0.2,
        breaker=None,
        sleep=time.sleep,
        session=None,
    ):
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.internal_token = internal_token
        self.timeout = timeout
        self.retries = retries
        self.backoff_base = backoff_base
        self.breaker = breaker or CircuitBreaker(name)
        self._sleep = sleep
        self.session = session or requests.Session()

    def _headers(self, extra=None):
        h = {}
        if has_request_context() and g.get("trace_id"):
            h[TRACE_HEADER] = g.trace_id
        if self.internal_token:
            h["X-Internal-Token"] = self.internal_token
        if extra:
            h.update(extra)
        return h

    def request(self, method, path, retries=None, timeout=None, raise_on_5xx=True, **kwargs):
        """retries/timeout: override per panggilan. Panggilan TIDAK idempoten (mis. POST membuat
        pesanan tanpa Idempotency-Key) wajib retries=0, kalau tidak bisa menghasilkan duplikat.
        raise_on_5xx=False: respons 5xx dari layanan yang hidup diteruskan apa adanya (dipakai proxy gateway)."""
        if not self.breaker.allow():
            raise CircuitOpenError(f"circuit '{self.name}' terbuka")
        headers = self._headers(kwargs.pop("headers", None))
        url = f"{self.base_url}{path}"
        n_retries = self.retries if retries is None else retries
        last_exc = None
        for attempt in range(n_retries + 1):
            try:
                resp = self.session.request(
                    method, url, headers=headers, timeout=timeout or self.timeout, **kwargs
                )
                if resp.status_code >= 500 and raise_on_5xx:
                    raise ServiceUnavailable(f"{self.name} membalas {resp.status_code}")
                self.breaker.record_success()
                return resp
            except (requests.RequestException, ServiceUnavailable) as exc:
                last_exc = exc
                self.breaker.record_failure()
                if attempt < n_retries and self.breaker.allow():
                    delay = self.backoff_base * (2**attempt) * (0.5 + random.random() / 2)
                    self._sleep(delay)
                else:
                    break
        raise ServiceUnavailable(f"{self.name} tidak tersedia: {last_exc}")

    def get(self, path, **kw):
        return self.request("GET", path, **kw)

    def post(self, path, **kw):
        return self.request("POST", path, **kw)
