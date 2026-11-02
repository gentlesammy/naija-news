"""Application-owned Redis pools: isolation and lifetime, without network access."""

import gc
import weakref
from unittest.mock import Mock

import pytest
from flask import Flask

from app import create_app
from app.extensions import redis_client


def test_clients_follow_nested_app_contexts() -> None:
    first = create_app("testing", {"REDIS_URL": "redis://localhost:6379/13"})
    second = create_app("testing", {"REDIS_URL": "redis://localhost:6379/14"})
    with first.app_context():
        one = redis_client.client
        assert one is first.extensions["redis"]
        assert one.connection_pool.connection_kwargs["db"] == 13
        with second.app_context():
            two = redis_client.client
            assert two is second.extensions["redis"]
            assert two.connection_pool.connection_kwargs["db"] == 14
            assert two.connection_pool is not one.connection_pool
        assert redis_client.client is one


def test_client_requires_app_context() -> None:
    with pytest.raises(RuntimeError, match="application context"):
        _ = redis_client.client


def test_context_exit_does_not_close_active_pool(monkeypatch: pytest.MonkeyPatch) -> None:
    app = create_app("testing")
    close = Mock()
    monkeypatch.setattr(app.extensions["redis"], "close", close)
    with app.app_context():
        with app.test_request_context("/"):
            assert redis_client.client is app.extensions["redis"]
        close.assert_not_called()
    close.assert_not_called()


def test_dispose_is_idempotent_and_does_not_close_other_app(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first, second = Flask("first"), Flask("second")
    for app in (first, second):
        app.config.update(REDIS_URL="redis://localhost:6379/15", HEALTHCHECK_TIMEOUT_SECONDS=2)
    clients = [Mock(), Mock()]
    monkeypatch.setattr("app.extensions.Redis.from_url", Mock(side_effect=clients))
    for app in (first, second):
        redis_client.init_app(app)
    redis_client.close_app(first)
    redis_client.close_app(first)
    clients[0].close.assert_called_once_with()
    clients[1].close.assert_not_called()
    with second.app_context():
        assert redis_client.client is clients[1]
    redis_client.close_app(second)


def test_app_collection_closes_owned_client(monkeypatch: pytest.MonkeyPatch) -> None:
    app = Flask("collectable")
    app.config.update(REDIS_URL="redis://localhost:6379/15", HEALTHCHECK_TIMEOUT_SECONDS=2)
    client = Mock()
    monkeypatch.setattr("app.extensions.Redis.from_url", Mock(return_value=client))
    redis_client.init_app(app)
    ref = weakref.ref(app)
    del app
    gc.collect()
    assert ref() is None
    client.close.assert_called_once_with()
