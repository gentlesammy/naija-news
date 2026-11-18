"""Application logging: JSON lines with a request ID, plus one access log line per request."""

from __future__ import annotations

import json
import logging
import re
import sys
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from flask import Flask, Response, g, has_request_context, request

from app.core.admin_http import private_path

REQUEST_ID_HEADER = "X-Request-ID"
# Accept a caller-supplied ID only if it is short and safe to echo into logs/headers.
_SAFE_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{8,128}$")

# Standard LogRecord attributes; anything else passed via `extra=` is emitted as a field.
_RESERVED = set(vars(logging.LogRecord("", 0, "", 0, "", None, None))) | {"message", "asctime"}

_HANDLER_MARKER = "_naijanews_handler"


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = g.get("request_id") if has_request_context() else None
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for key, value in vars(record).items():
            if key not in _RESERVED and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


class TextFormatter(logging.Formatter):
    def __init__(self) -> None:
        super().__init__("%(asctime)s %(levelname)-7s [%(request_id)s] %(name)s: %(message)s")


def configure_logging(app: Flask) -> None:
    """Install one stdout handler on the root logger. Safe to call repeatedly (tests)."""
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, _HANDLER_MARKER, False):
            root.removeHandler(handler)

    handler = logging.StreamHandler(sys.stdout)
    setattr(handler, _HANDLER_MARKER, True)
    handler.setFormatter(JsonFormatter() if app.config["LOG_JSON"] else TextFormatter())
    handler.addFilter(RequestIdFilter())
    root.addHandler(handler)
    root.setLevel(app.config["LOG_LEVEL"])

    # We emit our own access log below; silence werkzeug's duplicate dev-server lines.
    logging.getLogger("werkzeug").setLevel(logging.WARNING)

    _register_request_hooks(app)


def _register_request_hooks(app: Flask) -> None:
    access_log = logging.getLogger("app.access")

    @app.before_request
    def _start_request() -> None:
        incoming = request.headers.get(REQUEST_ID_HEADER, "")
        admin = request.path == "/api/v1/admin" or request.path.startswith("/api/v1/admin/")
        g.request_id = (
            incoming if not admin and _SAFE_REQUEST_ID.match(incoming) else uuid.uuid4().hex
        )
        g.request_started = time.perf_counter()

    @app.after_request
    def _finish_request(response: Response) -> Response:
        response.headers[REQUEST_ID_HEADER] = g.get("request_id", "")
        started = g.get("request_started")
        duration_ms = round((time.perf_counter() - started) * 1000, 2) if started else None
        # Health probes run every few seconds; keep them out of INFO logs.
        level = logging.DEBUG if request.path.startswith("/api/v1/health") else logging.INFO
        access_log.log(
            level,
            "request",
            extra={
                "method": request.method,
                "path": private_path(request.path),
                "status": response.status_code,
                "duration_ms": duration_ms,
            },
        )
        return response
