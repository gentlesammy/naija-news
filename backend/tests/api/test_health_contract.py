"""Health responses and the committed OpenAPI describe the same contract."""

import json
from pathlib import Path

import pytest
from flask.testing import FlaskClient

from app.schemas.health import LivenessSchema, ReadinessProblemSchema, ReadinessSchema
from app.services import health


@pytest.mark.parametrize(
    ("path", "schema", "component"),
    [
        ("/api/v1/health", LivenessSchema, "Liveness"),
        ("/api/v1/health/ready", ReadinessSchema, "Readiness"),
    ],
)
def test_success_matches_schema_and_openapi(
    client: FlaskClient,
    healthy_dependencies: None,
    path: str,
    schema,
    component: str,
) -> None:
    response = client.get(path)
    body = response.get_json()
    assert not schema().validate(body)
    assert set(body) == {"data", "meta"}
    assert response.headers["X-Request-ID"]
    spec = client.get("/api/v1/openapi.json").get_json()
    content = spec["paths"][path]["get"]["responses"]["200"]["content"]
    assert set(content) == {"application/json"}
    assert content["application/json"]["schema"]["$ref"] == f"#/components/schemas/{component}"
    assert set(spec["components"]["schemas"][component]["required"]) == {"data", "meta"}


def test_failure_matches_schema_and_openapi(client: FlaskClient, monkeypatch) -> None:
    down = {"status": "down", "latency_ms": None, "error": "ConnectionError"}
    monkeypatch.setattr(health, "check_database", lambda: down)
    monkeypatch.setattr(health, "check_redis", lambda: down)
    response = client.get("/api/v1/health/ready")
    body = response.get_json()
    assert response.status_code == 503
    assert response.mimetype == "application/problem+json"
    assert not ReadinessProblemSchema().validate(body)
    assert set(body) == {
        "type",
        "title",
        "status",
        "code",
        "instance",
        "request_id",
        "detail",
        "checks",
    }
    spec = client.get("/api/v1/openapi.json").get_json()
    content = spec["paths"]["/api/v1/health/ready"]["get"]["responses"]["503"]["content"]
    assert set(content) == {"application/problem+json"}
    assert content["application/problem+json"]["schema"]["$ref"] == (
        "#/components/schemas/ReadinessProblem"
    )


def test_committed_openapi_matches_runtime(client: FlaskClient) -> None:
    path = Path(__file__).resolve().parents[3] / "docs/openapi/v1.json"
    assert json.loads(path.read_text(encoding="utf-8")) == (
        client.get("/api/v1/openapi.json").get_json()
    )


def test_default_error_media_type_matches_runtime(client: FlaskClient) -> None:
    response = client.post("/api/v1/health")
    assert response.status_code == 405
    spec = client.get("/api/v1/openapi.json").get_json()
    reference = spec["paths"]["/api/v1/health"]["get"]["responses"]["default"]["$ref"]
    default = spec["components"]["responses"][reference.rsplit("/", 1)[1]]
    assert set(default["content"]) == {response.mimetype} == {"application/problem+json"}
