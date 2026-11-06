"""Sender serialization, fixed transport, disabled defaults, and task composition."""

import hashlib
import hmac
from collections.abc import Iterator
from unittest.mock import Mock

import httpx
import pytest
import respx
from flask import Flask

from app import create_app
from app.config import ConfigError
from app.core import revalidate, security
from app.tasks import revalidate as tasks


@pytest.fixture
def enabled_app() -> Flask:
    return create_app(
        "testing",
        overrides={
            "REVALIDATION_ENABLED": True,
            "REVALIDATION_SECRET": "unit-test-" * 8,
        },
    )


def test_exact_sorted_signed_bytes_and_timestamp(
    enabled_app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(revalidate.time, "time", lambda: 1700000000.9)
    with enabled_app.app_context():
        packet = revalidate.sign_revalidation(["tag:tinubu", "articles", "tag:tinubu"])
    assert packet.body == b'{"tags":["articles","tag:tinubu"]}'
    assert packet.timestamp == "1700000000"
    expected = hmac.new(
        ("unit-test-" * 8).encode(), b"1700000000." + packet.body, hashlib.sha256
    ).hexdigest()
    assert packet.signature == "sha256=" + expected
    tampered = hmac.new(
        ("unit-test-" * 8).encode(), b"1700000061." + packet.body, hashlib.sha256
    ).hexdigest()
    assert not hmac.compare_digest(expected, tampered)


@pytest.mark.parametrize(
    "tags",
    [
        [],
        ["global"],
        ["tag_dictionary"],
        ["unknown:x"],
        ["story:0"],
        ["tag:x\n"],
        [f"story:{i + 1}" for i in range(101)],
    ],
)
def test_invalid_sender_tags_fail_before_transport(enabled_app: Flask, tags: list[str]) -> None:
    with enabled_app.app_context(), pytest.raises(ValueError):
        revalidate.sign_revalidation(tags)


@pytest.mark.parametrize(
    "origin",
    [
        "file:///tmp/test",
        "ftp://frontend",
        "http://user:password@frontend",
        "http://frontend/path",
        "http://frontend?url=example.com",
        "http://frontend#fragment",
        "http://frontend:0",
        "http://frontend:99999",
        "http://frontend\\evil",
        "http://frontend\n",
        "http://",
        "http://frontend/internal/revalidate",
    ],
)
def test_invalid_fixed_origins_reject_startup(origin: str) -> None:
    with pytest.raises(ConfigError):
        create_app("testing", overrides={"REVALIDATION_FRONTEND_ORIGIN": origin})


@pytest.mark.parametrize("secret", ["", "short", "change-me-with-at-least-32-random-characters"])
def test_enabled_sender_requires_a_real_configured_secret(secret: str) -> None:
    with pytest.raises(ConfigError):
        create_app(
            "testing", overrides={"REVALIDATION_ENABLED": True, "REVALIDATION_SECRET": secret}
        )


def test_disabled_default_never_posts(app: Flask, respx_mock: respx.MockRouter) -> None:
    with app.app_context():
        assert not app.config["REVALIDATION_ENABLED"]
        assert not revalidate.send_revalidation(["articles"])
    assert len(respx_mock.calls) == 0


def test_fixed_private_destination_and_headers(
    enabled_app: Flask, respx_mock: respx.MockRouter
) -> None:
    route = respx_mock.post("http://frontend:3000/internal/revalidate").respond(204)
    with enabled_app.app_context():
        assert revalidate.send_revalidation(["articles", "tag:tinubu"])
    request = route.calls[0].request
    assert request.headers["Content-Type"] == "application/json"
    stamp = request.headers["X-Revalidation-Timestamp"]
    digest = hmac.new(
        ("unit-test-" * 8).encode(), stamp.encode() + b"." + request.content, hashlib.sha256
    ).hexdigest()
    assert request.headers["X-Revalidation-Signature"] == "sha256=" + digest


@pytest.mark.parametrize("status", [302, 401, 500])
def test_redirects_and_errors_are_not_success(
    enabled_app: Flask,
    respx_mock: respx.MockRouter,
    status: int,
) -> None:
    route = respx_mock.post("http://frontend:3000/internal/revalidate").respond(
        status, headers={"Location": "http://127.0.0.1:1/redirect"}
    )
    with enabled_app.app_context():
        assert not revalidate.send_revalidation(["articles"])
    assert route.call_count == len(respx_mock.calls) == 1


class OversizedBody(httpx.SyncByteStream):
    def __iter__(self) -> Iterator[bytes]:
        yield b"x" * security.INTERNAL_RESPONSE_LIMIT
        yield b"x"


@pytest.mark.parametrize("mode", ["header", "stream", "timeout", "deadline"])
def test_transport_bounds_and_failures(
    enabled_app: Flask,
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    route = respx_mock.post("http://frontend:3000/internal/revalidate")
    if mode == "header":
        route.respond(200, headers={"Content-Length": str(security.INTERNAL_RESPONSE_LIMIT + 1)})
    elif mode == "stream":
        route.mock(return_value=httpx.Response(200, stream=OversizedBody()))
    elif mode == "timeout":
        route.mock(side_effect=httpx.ReadTimeout("do-not-log-sensitive-details"))
    else:
        ticks = iter([0.0, 6.0])
        monkeypatch.setattr(security, "monotonic", lambda: next(ticks))
        route.respond(200, content=b"ok")
    with enabled_app.app_context():
        assert not revalidate.send_revalidation(["articles"])
    assert "do-not-log-sensitive-details" not in caplog.text


def test_request_bound_and_runtime_origin_recheck(
    enabled_app: Flask, respx_mock: respx.MockRouter
) -> None:
    with enabled_app.app_context():
        packet = revalidate.sign_revalidation(["articles"])
        with pytest.raises(security.TooLargeError):
            security.post_internal_revalidation(
                b"x" * (security.INTERNAL_REQUEST_LIMIT + 1),
                timestamp=packet.timestamp,
                signature=packet.signature,
            )
        enabled_app.config["REVALIDATION_FRONTEND_ORIGIN"] = "http://frontend/unsafe-path"
        with pytest.raises(ConfigError):
            revalidate.send_revalidation(["articles"])
    assert len(respx_mock.calls) == 0


def test_task_is_thin_and_uses_consumed_queue(
    enabled_app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = Mock(return_value="sent")
    monkeypatch.setattr(tasks, "flush_revalidation", run)
    assert tasks.flush_revalidation_task.run("ticket") == "sent"
    run.assert_called_once_with(ticket="ticket")
    assert tasks.flush_revalidation_task.queue == "celery"
    assert "app.tasks.revalidate" in enabled_app.config["CELERY_TASK_MODULES"]
    assert (
        enabled_app.config["CELERY"]["beat_schedule"]["recover-pending-revalidation"]["options"][
            "queue"
        ]
        == "celery"
    )


def test_disabled_default_schedules_no_recovery_tasks(app: Flask) -> None:
    assert "recover-pending-revalidation" not in app.config["CELERY"]["beat_schedule"]


def test_composition_uses_owner_broker_and_rejects_eager_recursion(
    enabled_app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    scheduler = enabled_app.extensions["revalidation_schedule"]
    with pytest.raises(RuntimeError, match="asynchronous"):
        scheduler(10, "ticket")
    enabled_app.config["CELERY"] = {**enabled_app.config["CELERY"], "task_always_eager": False}
    publish = Mock()
    monkeypatch.setattr(enabled_app.extensions["celery"], "send_task", publish)
    scheduler(10, "ticket")
    publish.assert_called_once_with(
        "revalidation.flush_pending", args=["ticket"], countdown=10, queue="celery"
    )
