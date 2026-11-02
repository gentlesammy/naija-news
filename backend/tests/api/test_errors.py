"""Centralised problem+json error handling."""

from __future__ import annotations

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app import create_app
from app.errors import Conflict, NotFound

PROBLEM = "application/problem+json"


@pytest.fixture
def app_with_error_routes() -> Flask:
    app = create_app("testing")

    @app.get("/_test/not-found")
    def _not_found():
        raise NotFound("Article 42 does not exist.")

    @app.get("/_test/conflict")
    def _conflict():
        raise Conflict(extra={"existing_id": 7})

    @app.get("/_test/crash")
    def _crash():
        raise RuntimeError("secret internal detail")

    return app


def test_unknown_route_is_problem_json(client: FlaskClient) -> None:
    response = client.get("/api/v1/does-not-exist", headers={"X-Request-ID": "req-abc12345"})

    assert response.status_code == 404
    assert response.mimetype == PROBLEM
    body = response.get_json()
    assert body["code"] == "not_found"
    assert body["status"] == 404
    assert body["instance"] == "/api/v1/does-not-exist"
    assert body["request_id"] == "req-abc12345"


def test_app_error_maps_to_status_and_code(app_with_error_routes: Flask) -> None:
    client = app_with_error_routes.test_client()

    response = client.get("/_test/not-found")
    assert response.status_code == 404
    assert response.get_json()["detail"] == "Article 42 does not exist."

    response = client.get("/_test/conflict")
    assert response.status_code == 409
    body = response.get_json()
    assert body["code"] == "conflict"
    assert body["existing_id"] == 7


def test_unhandled_exception_is_generic_500(
    app_with_error_routes: Flask, caplog: pytest.LogCaptureFixture
) -> None:
    response = app_with_error_routes.test_client().get("/_test/crash")

    assert response.status_code == 500
    assert response.mimetype == PROBLEM
    body = response.get_json()
    assert body["code"] == "internal_error"
    assert "secret internal detail" not in response.get_data(as_text=True)
    assert "detail" not in body
    # ...but the traceback is logged for operators.
    assert any(r.exc_info for r in caplog.records if r.getMessage() == "unhandled_exception")


def test_request_id_generated_when_missing(client: FlaskClient) -> None:
    response = client.get("/api/v1/health")
    assert len(response.headers["X-Request-ID"]) == 32


def test_unsafe_request_id_is_replaced(client: FlaskClient) -> None:
    # (CR/LF is already rejected by Werkzeug; this covers other log/header-unsafe input.)
    for unsafe in ("bad id <script>", "x" * 500, "short"):
        response = client.get("/api/v1/health", headers={"X-Request-ID": unsafe})
        request_id = response.headers["X-Request-ID"]
        assert request_id != unsafe
        assert len(request_id) == 32
