"""Liveness and readiness checks.

Liveness says the process can serve requests and never touches dependencies,
so a slow database cannot make Docker restart a healthy container. Readiness
checks PostgreSQL and Redis and reports each one separately.
"""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime
from typing import Any

from flask import current_app
from sqlalchemy import text

from app.errors import ServiceUnavailable
from app.extensions import db, redis_client

logger = logging.getLogger(__name__)

SERVICE_NAME = "naijanews-api"


def liveness() -> dict[str, Any]:
    return {
        "data": {
            "status": "ok",
            "service": SERVICE_NAME,
            "version": current_app.config["APP_VERSION"],
            "time": datetime.now(UTC),
        },
        "meta": {},
    }


def _timed(check_name: str, fn: Any) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        fn()
    except Exception as exc:  # report any failure as "down"; never raise from a probe
        logger.warning("readiness_check_failed", extra={"check": check_name, "error": repr(exc)})
        # Expose only the exception class: details can include hostnames or credentials.
        return {"status": "down", "latency_ms": None, "error": type(exc).__name__}
    return {"status": "ok", "latency_ms": round((time.perf_counter() - started) * 1000, 2)}


def check_database() -> dict[str, Any]:
    def _ping() -> None:
        with db.engine.connect() as conn:
            conn.execute(text("SELECT 1"))

    return _timed("database", _ping)


def check_redis() -> dict[str, Any]:
    return _timed("redis", redis_client.client.ping)


def readiness() -> dict[str, Any]:
    """Check dependencies and raise a standard application error when unavailable."""
    checks = {"database": check_database(), "redis": check_redis()}
    if any(check["status"] != "ok" for check in checks.values()):
        raise ServiceUnavailable("A dependency is unavailable.", extra={"checks": checks})
    return {"data": {"status": "ok", "checks": checks}, "meta": {}}
