"""GET /api/v1/health and /api/v1/health/ready."""

from __future__ import annotations

from datetime import datetime

import pytest
from flask.testing import FlaskClient

from app.services import health


def test_liveness_returns_ok(client: FlaskClient) -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.mimetype == "application/json"
    envelope = response.get_json()
    assert set(envelope) == {"data", "meta"}
    assert envelope["meta"] == {}
    body = envelope["data"]
    assert body["status"] == "ok"
    assert body["service"] == "naijanews-api"
    assert body["version"]
    assert datetime.fromisoformat(body["time"]).tzinfo is not None  # always UTC-aware


def test_liveness_does_not_touch_dependencies(
    client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode() -> None:
        raise AssertionError("liveness must not check dependencies")

    monkeypatch.setattr(health, "check_database", explode)
    monkeypatch.setattr(health, "check_redis", explode)

    assert client.get("/api/v1/health").status_code == 200


def test_readiness_ok_when_dependencies_up(client: FlaskClient, healthy_dependencies: None) -> None:
    response = client.get("/api/v1/health/ready")

    assert response.status_code == 200
    envelope = response.get_json()
    assert set(envelope) == {"data", "meta"}
    assert envelope["meta"] == {}
    body = envelope["data"]
    assert body["status"] == "ok"
    assert body["checks"]["database"]["status"] == "ok"
    assert body["checks"]["redis"]["status"] == "ok"


@pytest.mark.parametrize("failing", ["database", "redis"])
def test_readiness_503_when_a_dependency_is_down(
    client: FlaskClient, monkeypatch: pytest.MonkeyPatch, failing: str
) -> None:
    down = {"status": "down", "latency_ms": None, "error": "OperationalError"}
    up = {"status": "ok", "latency_ms": 1.0}
    monkeypatch.setattr(health, "check_database", lambda: down if failing == "database" else up)
    monkeypatch.setattr(health, "check_redis", lambda: down if failing == "redis" else up)

    response = client.get("/api/v1/health/ready")

    assert response.status_code == 503
    body = response.get_json()
    assert response.mimetype == "application/problem+json"
    assert body["status"] == 503
    assert body["code"] == "service_unavailable"
    assert body["request_id"] == response.headers["X-Request-ID"]
    assert body["instance"] == "/api/v1/health/ready"
    assert body["checks"][failing]["status"] == "down"


def test_dependency_check_hides_error_details(app) -> None:
    def leaky() -> None:
        raise RuntimeError("password=hunter2 host=10.0.0.5")

    result = health._timed("database", leaky)

    assert result == {"status": "down", "latency_ms": None, "error": "RuntimeError"}


def test_health_is_get_only(client: FlaskClient) -> None:
    response = client.post("/api/v1/health")

    assert response.status_code == 405
    assert response.mimetype == "application/problem+json"
    assert "GET" in response.headers["Allow"]
