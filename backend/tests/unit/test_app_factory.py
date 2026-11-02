"""Application factory, configuration validation, and extension wiring."""

from __future__ import annotations

import pytest
from flask import Flask

from app import create_app
from app.config import INSECURE_SECRET_KEY, ConfigError
from app.extensions import db, redis_client

STRONG_SECRET = "x" * 48


def test_create_app_testing_config(app: Flask) -> None:
    assert app.config["APP_ENV"] == "testing"
    assert app.testing is True
    assert app.debug is False


def test_extensions_are_registered(app: Flask) -> None:
    for name in ("sqlalchemy", "migrate", "flask-smorest", "celery", "redis"):
        assert name in app.extensions, name
    with app.app_context():
        assert db.engine.url.drivername == "postgresql+psycopg"
        assert redis_client.client is app.extensions["redis"]


def test_engine_has_connect_timeout(app: Flask) -> None:
    # An unreachable DB must fail fast instead of hanging requests and probes.
    assert app.config["SQLALCHEMY_ENGINE_OPTIONS"]["connect_args"]["connect_timeout"] > 0


def test_celery_runs_tasks_in_app_context(app: Flask) -> None:
    celery = app.extensions["celery"]
    assert celery.conf.task_always_eager is True
    assert celery.conf.accept_content == ["json"]  # pickle is never accepted

    from app.tasks.health import ping

    assert "health.ping" in celery.tasks
    assert ping.delay().get(timeout=5) == "pong"


def test_v1_blueprints_are_mounted_under_prefix(app: Flask) -> None:
    rules = {rule.rule for rule in app.url_map.iter_rules()}
    assert {"/api/v1/health", "/api/v1/health/ready"} <= rules
    api_rules = [r for r in rules if r.startswith("/api/")]
    assert all(r.startswith("/api/v1/") for r in api_rules)


def test_overrides_are_applied() -> None:
    app = create_app("testing", overrides={"APP_VERSION": "9.9.9"})
    assert app.config["APP_VERSION"] == "9.9.9"


def test_unknown_app_env_is_rejected() -> None:
    with pytest.raises(ConfigError, match="Unknown APP_ENV"):
        create_app("staging")


def test_missing_database_url_is_rejected() -> None:
    with pytest.raises(ConfigError, match="DATABASE_URL"):
        create_app("testing", overrides={"SQLALCHEMY_DATABASE_URI": None})


@pytest.mark.parametrize(
    "origins",
    [["*"], ["https://naijanews.ng/"], ["naijanews.ng"]],
    ids=["wildcard", "trailing-slash", "no-scheme"],
)
def test_invalid_cors_origins_are_rejected(origins: list[str]) -> None:
    with pytest.raises(ConfigError):
        create_app("testing", overrides={"CORS_ORIGINS": origins})


def _production(**overrides: object) -> Flask:
    base = {
        "SECRET_KEY": STRONG_SECRET,
        "CORS_ORIGINS": ["https://naijanews.ng"],
        "SQLALCHEMY_DATABASE_URI": "postgresql+psycopg://u:p@db:5432/naijanews",
    }
    return create_app("production", overrides={**base, **overrides})


def test_production_accepts_safe_config() -> None:
    app = _production()
    assert app.config["APP_ENV"] == "production"
    assert app.debug is False


@pytest.mark.parametrize("secret", [INSECURE_SECRET_KEY, "short", ""])
def test_production_rejects_weak_secret_key(secret: str) -> None:
    with pytest.raises(ConfigError, match="SECRET_KEY"):
        _production(SECRET_KEY=secret)


def test_production_rejects_debug() -> None:
    with pytest.raises(ConfigError, match="DEBUG"):
        _production(DEBUG=True)


def test_production_rejects_plain_http_cors_origin() -> None:
    with pytest.raises(ConfigError, match="https"):
        _production(CORS_ORIGINS=["http://naijanews.ng"])


def test_production_can_hide_api_docs() -> None:
    # Explicit override: a developer's .env may set API_DOCS_ENABLED=true.
    client = _production(API_DOCS_ENABLED=False).test_client()
    assert client.get("/docs").status_code == 404
    assert client.get("/api/v1/openapi.json").status_code == 404
