"""Readiness against real PostgreSQL and Redis.

Run inside Docker Compose (``docker compose run --rm api pytest -m integration``)
or locally with TEST_DATABASE_URL and TEST_REDIS_URL set.
"""

from __future__ import annotations

import pytest
from flask.testing import FlaskClient

pytestmark = pytest.mark.integration


def test_readiness_with_real_dependencies(client: FlaskClient) -> None:
    response = client.get("/api/v1/health/ready")

    body = response.get_json()["data"]
    assert response.status_code == 200, body
    assert body["checks"]["database"]["status"] == "ok"
    assert body["checks"]["redis"]["status"] == "ok"
