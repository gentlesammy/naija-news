"""CORS allowlist and OpenAPI / Swagger UI."""

from __future__ import annotations

import pytest
from flask.testing import FlaskClient

ALLOWED = "http://localhost:3000"


def test_cors_allows_approved_origin(client: FlaskClient) -> None:
    response = client.get("/api/v1/health", headers={"Origin": ALLOWED})

    assert response.headers["Access-Control-Allow-Origin"] == ALLOWED
    assert "Access-Control-Allow-Credentials" not in response.headers


def test_cors_rejects_unknown_origin(client: FlaskClient) -> None:
    response = client.get("/api/v1/health", headers={"Origin": "https://evil.example"})

    assert response.status_code == 200  # the request itself is not blocked server-side...
    assert "Access-Control-Allow-Origin" not in response.headers  # ...but browsers will block it


def test_cors_preflight_for_approved_origin(client: FlaskClient) -> None:
    response = client.options(
        "/api/v1/health",
        headers={"Origin": ALLOWED, "Access-Control-Request-Method": "GET"},
    )

    assert response.headers["Access-Control-Allow-Origin"] == ALLOWED
    assert "GET" in response.headers["Access-Control-Allow-Methods"]


def test_cors_not_applied_outside_api(client: FlaskClient) -> None:
    response = client.get("/docs", headers={"Origin": ALLOWED})
    assert "Access-Control-Allow-Origin" not in response.headers


def test_swagger_ui_is_served(client: FlaskClient) -> None:
    response = client.get("/docs")

    assert response.status_code == 200
    assert "swagger-ui" in response.get_data(as_text=True)


def test_openapi_document_describes_v1(client: FlaskClient) -> None:
    response = client.get("/api/v1/openapi.json")

    assert response.status_code == 200
    spec = response.get_json()
    assert spec["openapi"].startswith("3.")
    assert spec["info"]["title"] == "NaijaNews API"
    assert spec["info"]["version"] == "v1"
    assert "/api/v1/health" in spec["paths"]
    assert "/api/v1/health/ready" in spec["paths"]
    assert "503" in spec["paths"]["/api/v1/health/ready"]["get"]["responses"]
    # Error responses are documented with our problem+json schema.
    assert "Problem" in spec["components"]["schemas"]


@pytest.mark.parametrize("method", ["get", "options"])
@pytest.mark.parametrize(
    "path",
    ["/api/v1/admin", "/api/v1/admin/auth/login", "/api/v1/unknown", "/api/v1/tags-extra"],
)
def test_private_and_unknown_paths_never_receive_cors(client, method, path):
    response = getattr(client, method)(
        path, headers={"Origin": ALLOWED, "Access-Control-Request-Method": "GET"}
    )
    assert not any(name.lower().startswith("access-control-") for name, _ in response.headers)


def test_cors_is_only_for_read_methods(client):
    response = client.post("/api/v1/tags", headers={"Origin": ALLOWED})
    assert response.status_code == 405
    assert "Access-Control-Allow-Origin" not in response.headers


def test_cors_matches_origins_exactly_and_exposes_protocol_headers(app):
    from app import create_app

    app = create_app("testing", {"CORS_ORIGINS": ["https://news.example.com"]})
    client = app.test_client()
    for origin in (
        "https://newsXexample.com",
        "https://news.example.com.evil",
        "https://NEWS.example.com",
    ):
        assert (
            "Access-Control-Allow-Origin"
            not in client.get("/api/v1/health", headers={"Origin": origin}).headers
        )
    response = client.get("/api/v1/health", headers={"Origin": "https://news.example.com"})
    assert response.headers["Access-Control-Allow-Origin"] == "https://news.example.com"
    assert {"ETag", "Retry-After", "X-Request-ID", "Age", "Date", "Cache-Control", "Expires"} <= {
        name.strip() for name in response.headers["Access-Control-Expose-Headers"].split(",")
    }
    assert "Access-Control-Allow-Credentials" not in response.headers
