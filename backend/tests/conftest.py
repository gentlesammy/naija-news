"""Shared pytest fixtures.

Unit and API tests never open a network connection: dependency checks are
stubbed. Tests marked ``integration`` talk to real PostgreSQL/Redis and are
skipped unless TEST_DATABASE_URL and TEST_REDIS_URL are set.
"""

from __future__ import annotations

import os

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app import create_app

pytest_plugins = ("tests.phase3_gates",)


@pytest.fixture
def app() -> Flask:
    return create_app("testing")


@pytest.fixture
def client(app: Flask) -> FlaskClient:
    return app.test_client()


@pytest.fixture
def healthy_dependencies(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services import health

    monkeypatch.setattr(health, "check_database", lambda: {"status": "ok", "latency_ms": 1.0})
    monkeypatch.setattr(health, "check_redis", lambda: {"status": "ok", "latency_ms": 0.5})


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if os.environ.get("TEST_DATABASE_URL") and os.environ.get("TEST_REDIS_URL"):
        return
    skip = pytest.mark.skip(reason="set TEST_DATABASE_URL and TEST_REDIS_URL to run")
    for item in items:
        if "integration" in item.keywords:
            item.add_marker(skip)
