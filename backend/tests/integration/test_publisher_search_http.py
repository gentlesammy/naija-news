"""Additive publisher query HTTP contract, quota sharing and discovery compatibility."""

from datetime import UTC, datetime

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from app import create_app
from app.core import response_cache
from app.extensions import db, redis_client
from tests.contracts import validate_response
from tests.factories import create_publisher
from tests.integration.conftest import IsolatedHTTPClient

pytestmark = pytest.mark.integration
PATH = "/api/v1/publishers"
ORIGIN = "http://localhost:3000"


@pytest.fixture(autouse=True)
def isolated(integration_app, clean_database, monkeypatch):
    redis_client.client.flushdb()
    stamp = float(int(datetime.now(UTC).timestamp()) // 5 * 5)
    monkeypatch.setattr(response_cache, "now", lambda: stamp)
    yield
    db.session.remove()
    redis_client.client.flushdb()


def limited_app(dedicated=30, shared=120):
    app = create_app(
        "testing",
        {
            "RATELIMIT_ENABLED": True,
            "SEARCH_RATE_LIMIT_PER_MINUTE": dedicated,
            "PUBLIC_RATE_LIMIT_PER_MINUTE": shared,
        },
    )
    app.test_client_class = IsolatedHTTPClient
    return app


def problem(response, status, code):
    assert response.status_code == status, response.json
    assert response.mimetype == "application/problem+json"
    assert response.json["status"] == status and response.json["code"] == code
    assert response.json["request_id"] == response.headers["X-Request-ID"]
    assert response.headers["Cache-Control"] == "no-store" and "ETag" not in response.headers
    validate_response(response, PATH)


def publishers():
    values = []
    for slug, name in (("punch", "Punch"), ("oyo", "Ọ̀yọ́ News"), ("extra", "Punch Daily")):
        p = create_publisher(slug=slug)
        p.name = name
        db.session.flush()
        values.append(p.id)
    db.session.commit()
    return values


@pytest.mark.parametrize(
    "q,indexes",
    [
        ("Punch", [0, 2]),
        ("Oyo", [1]),
        ("punchng", [0, 2]),
        ("zznomatch", []),
        ("!!!", []),
        ("xx", []),
        ("x" * 200, []),
    ],
)
def test_query_success_matches_openapi(integration_app, q, indexes):
    expected = publishers()
    response = (
        limited_app().test_client().get(PATH, query_string={"q": q}, headers={"Origin": ORIGIN})
    )
    assert response.status_code == 200, response.json
    assert [p["id"] for p in response.json["data"]] == [expected[i] for i in indexes]
    assert response.json["meta"] == {"next_cursor": None, "has_more": False}
    assert response.headers["Cache-Control"].startswith("public, max-age=")
    assert "ETag" in response.headers and response.headers["Age"] == "0"
    assert response.headers["Access-Control-Allow-Origin"] == ORIGIN
    assert all(set(p) == {"id", "slug", "name", "website_url"} for p in response.json["data"])
    validate_response(response, PATH)


def test_query_cache_isolation_and_original_discovery_validators(integration_app):
    wanted = publishers()
    client = limited_app().test_client()
    discovery = client.get(PATH)
    assert discovery.status_code == 200 and "ETag" in discovery.headers
    assert [p["id"] for p in discovery.json["data"]] == [wanted[0], wanted[2], wanted[1]]
    etag = discovery.headers["ETag"]
    for q, expected in (("Oyo", [wanted[1]]), ("Punch", [wanted[0], wanted[2]])):
        response = client.get(PATH, query_string={"q": q}, headers={"If-None-Match": etag})
        assert response.status_code == 200 and response.headers["ETag"] != etag
        assert [p["id"] for p in response.json["data"]] == expected
        assert response.headers["Cache-Control"].startswith("public, max-age=")
    unchanged = client.get(PATH, headers={"If-None-Match": etag})
    assert unchanged.status_code == 304 and unchanged.data == b""
    validate_response(unchanged, PATH)


def test_query_navigation_and_bodyless_head_consume_dedicated_budget(integration_app):
    wanted = publishers()
    client = limited_app(dedicated=3).test_client()
    first = client.get(PATH + "?q=Punch&limit=1")
    assert first.status_code == 200 and first.json["meta"]["has_more"]
    second = client.get(
        PATH, query_string={"q": "PUNCH", "limit": 100, "cursor": first.json["meta"]["next_cursor"]}
    )
    assert [p["id"] for p in first.json["data"] + second.json["data"]] == [wanted[0], wanted[2]]
    assert second.json["meta"] == {"has_more": False, "next_cursor": None}
    for response in (first, second):
        validate_response(response, PATH)
    head = client.head(PATH + "?q=Punch")
    assert head.status_code == 200 and head.data == b""
    assert head.headers["Cache-Control"].startswith("public, max-age=") and "ETag" in head.headers
    validate_response(head, PATH)
    rejected = client.head(PATH + "?q=Punch")
    assert rejected.status_code == 429 and rejected.data == b""
    assert rejected.headers["Retry-After"].isdigit()
    validate_response(rejected, PATH)


@pytest.mark.parametrize(
    "query,status,code",
    [
        ([("q", "")], 400, "invalid_publisher_query"),
        ([("q", " ")], 400, "invalid_publisher_query"),
        ([("q", "x")], 400, "invalid_publisher_query"),
        ([("q", "x" * 201)], 400, "invalid_publisher_query"),
        ([("q", "\x00Punch")], 400, "invalid_publisher_query"),
        ([("q", "\u0300\u0301")], 400, "invalid_publisher_query"),
        ([("q", "Punch"), ("q", "Oyo")], 422, "validation_failed"),
        ([("q", ""), ("limit", "0")], 422, "validation_failed"),
        ([("q", "Punch"), ("unknown", "x")], 422, "validation_failed"),
        ([("q", "Punch"), ("cursor", "bad")], 400, "invalid_cursor"),
    ],
)
def test_invalid_mode_input_counts_before_validation(integration_app, query, status, code):
    client = limited_app(dedicated=1).test_client()
    problem(client.get(PATH, query_string=query), status, code)
    response = client.get(PATH, query_string=query)
    problem(response, 429, "rate_limited")
    assert response.headers["Retry-After"].isdigit()


def test_search_and_publisher_mode_share_budget_across_apps(integration_app):
    a, b = limited_app(dedicated=3).test_client(), limited_app(dedicated=3).test_client()
    assert a.get("/api/v1/search").status_code == 400
    assert b.get(PATH + "?q=").status_code == 400
    assert a.get(PATH + "?q=x&q=xx").status_code == 422
    problem(b.get(PATH + "?q=Punch"), 429, "rate_limited")
    assert a.get("/api/v1/search?q=Tinubu").status_code == 429
    # Only list query mode joins the extra scope; existing discovery/detail behavior remains.
    assert a.get(PATH + "?limit=0").status_code == 422
    assert b.get(PATH + "/missing?q=x").status_code == 422
    assert b.get(PATH).status_code == 200


def test_publisher_query_also_consumes_the_shared_news_budget(integration_app):
    client = limited_app(shared=2).test_client()
    assert client.get(PATH + "?q=").status_code == 400
    assert client.get("/api/v1/tags?limit=0").status_code == 422
    problem(client.get(PATH + "?q=Punch"), 429, "rate_limited")


def test_limiter_outage_precedes_invalid_query_and_options_is_exempt(integration_app, monkeypatch):
    app = limited_app()

    def offline(*args, **kwargs):
        raise RedisConnectionError("synthetic limiter outage")

    monkeypatch.setattr(
        app.extensions["public_limiter"].storage.get_connection(), "evalsha", offline
    )
    client = app.test_client()
    response = client.get(PATH + "?q=", headers={"Origin": ORIGIN})
    problem(response, 503, "service_unavailable")
    assert response.headers["Retry-After"] == "5"
    assert response.headers["Access-Control-Allow-Origin"] == ORIGIN
    preflight = client.options(
        PATH + "?q=", headers={"Origin": ORIGIN, "Access-Control-Request-Method": "GET"}
    )
    assert (
        preflight.status_code == 200 and preflight.headers["Access-Control-Allow-Origin"] == ORIGIN
    )


def test_query_cursor_cannot_cross_into_discovery_or_other_queries(integration_app):
    publishers()
    client = limited_app().test_client()
    first = client.get(PATH + "?q=Punch&limit=1")
    token = first.json["meta"]["next_cursor"]
    for query in ({"cursor": token}, {"q": "Oyo", "cursor": token}):
        problem(client.get(PATH, query_string=query), 400, "invalid_cursor")


def test_query_mode_keeps_existing_cors_and_socket_identity_rules(integration_app):
    client = limited_app(dedicated=1).test_client()
    assert (
        client.get(PATH + "?q=", environ_overrides={"REMOTE_ADDR": "192.0.2.1"}).status_code == 400
    )
    response = client.get(
        PATH + "?q=",
        environ_overrides={"REMOTE_ADDR": "::ffff:192.0.2.1"},
        headers={"X-Forwarded-For": "192.0.2.2", "Origin": "https://untrusted.example"},
    )
    problem(response, 429, "rate_limited")
    assert "Access-Control-Allow-Origin" not in response.headers
    assert (
        client.get(PATH + "?q=", environ_overrides={"REMOTE_ADDR": "192.0.2.2"}).status_code == 400
    )
    admin = client.get("/api/v1/admin/publishers?q=Punch", headers={"Origin": ORIGIN})
    assert "Access-Control-Allow-Origin" not in admin.headers
