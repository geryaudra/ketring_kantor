"""Log JSON terstruktur + ID jejak (trace id) lintas layanan + metrik sederhana."""
import json
import logging
import sys
import time
import uuid
from collections import defaultdict
from threading import Lock

from flask import g, has_request_context, jsonify, request

TRACE_HEADER = "X-Trace-Id"


class JsonFormatter(logging.Formatter):
    def __init__(self, service: str):
        super().__init__()
        self.service = service

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created))
            + f".{int(record.msecs):03d}Z",
            "level": record.levelname,
            "service": self.service,
            "trace_id": getattr(record, "trace_id", None)
            or (g.get("trace_id") if has_request_context() else None),
            "msg": record.getMessage(),
        }
        extra = getattr(record, "fields", None)
        if extra:
            payload.update(extra)
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def get_logger(service: str) -> logging.Logger:
    logger = logging.getLogger(service)
    if not any(getattr(h, "_pk", False) for h in logger.handlers):
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonFormatter(service))
        handler._pk = True  # type: ignore[attr-defined]
        logger.handlers = [handler]
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger


def log_event(logger: logging.Logger, msg: str, level=logging.INFO, **fields):
    logger.log(level, msg, extra={"fields": fields})


class Metrics:
    """Penghitung permintaan dalam format teks Prometheus (tanpa dependensi)."""

    def __init__(self, service: str):
        self.service = service
        self._lock = Lock()
        self.count = defaultdict(int)
        self.duration_sum = defaultdict(float)
        self.custom = defaultdict(int)

    def observe(self, method: str, path: str, status: int, seconds: float):
        key = (method, path, status)
        with self._lock:
            self.count[key] += 1
            self.duration_sum[key] += seconds

    def inc(self, name: str, n: int = 1):
        with self._lock:
            self.custom[name] += n

    def render(self) -> str:
        lines = [
            "# TYPE http_requests_total counter",
            "# TYPE http_request_duration_seconds_sum counter",
        ]
        with self._lock:
            for (m, p, s), c in sorted(self.count.items()):
                lab = f'service="{self.service}",method="{m}",path="{p}",status="{s}"'
                lines.append(f"http_requests_total{{{lab}}} {c}")
                lines.append(
                    f"http_request_duration_seconds_sum{{{lab}}} {self.duration_sum[(m, p, s)]:.6f}"
                )
            for name, v in sorted(self.custom.items()):
                lines.append(f'{name}{{service="{self.service}"}} {v}')
        return "\n".join(lines) + "\n"


def init_observability(app, service: str, internal_token: str | None = None):
    """Pasang trace id, access log JSON, /health, /metrics, dan cek token internal."""
    logger = get_logger(service)
    metrics = Metrics(service)
    app.extensions["metrics"] = metrics
    app.extensions["logger"] = logger
    open_paths = {"/health", "/metrics"}

    @app.before_request
    def _start():
        g.trace_id = request.headers.get(TRACE_HEADER) or uuid.uuid4().hex
        g.t0 = time.perf_counter()
        if internal_token and request.path not in open_paths:
            if request.headers.get("X-Internal-Token") != internal_token:
                return (
                    jsonify(error="unauthorized_internal", message="Token internal tidak valid"),
                    401,
                )
        return None

    @app.after_request
    def _finish(resp):
        dt = time.perf_counter() - g.get("t0", time.perf_counter())
        rule = request.url_rule.rule if request.url_rule else request.path
        metrics.observe(request.method, rule, resp.status_code, dt)
        resp.headers[TRACE_HEADER] = g.get("trace_id", "")
        if request.path not in open_paths:
            log_event(
                logger,
                "request",
                method=request.method,
                path=request.path,
                status=resp.status_code,
                duration_ms=round(dt * 1000, 2),
            )
        return resp

    @app.get("/health")
    def _health():
        return jsonify(status="ok", service=service)

    @app.get("/metrics")
    def _metrics():
        return metrics.render(), 200, {"Content-Type": "text/plain; version=0.0.4"}

    return logger
