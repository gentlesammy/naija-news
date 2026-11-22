"""ADR 0004 shared quotas against disposable Redis, including real HTTP reads."""

import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from limits.storage import RedisStorage
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import event

from app import create_app
from app.extensions import db, redis_client
from tests.factories import create_tag

pytestmark = pytest.mark.integration
ORIGIN = "http://localhost:3000"


@pytest.fixture(autouse=True)
def isolated(integration_app, clean_database):
    redis_client.client.flushdb()
    yield
    db.session.remove()
    redis_client.client.flushdb()


def limited_app(quota=3):
    return create_app("testing", {"RATELIMIT_ENABLED": True, "PUBLIC_RATE_LIMIT_PER_MINUTE": quota})


def get(client, path="/api/v1/tags?limit=0", **kwargs):
    db.session.remove()
    return client.get(path, **kwargs)


def assert_problem(response, status, code):
    assert response.status_code == status, response.json
    assert response.mimetype == "application/problem+json"
    assert response.json["status"] == status and response.json["code"] == code
    assert response.json["request_id"] == response.headers["X-Request-ID"]
    assert response.headers["Cache-Control"] == "no-store"
    assert "ETag" not in response.headers
    assert response.headers["Retry-After"].isdigit()


def test_quota_is_shared_across_apps_endpoints_and_methods(integration_app):
    first, second = limited_app(), limited_app()
    a, b = first.test_client(), second.test_client()
    assert get(a).status_code == 422
    assert get(b, "/api/v1/articles?limit=0").status_code == 422
    assert b.head("/api/v1/updates").status_code == 422
    rejected = get(a, headers={"Origin": ORIGIN, "X-Request-ID": "quota-test-request"})
    assert_problem(rejected, 429, "rate_limited")
    assert 1 <= int(rejected.headers["Retry-After"]) <= 60
    assert rejected.headers["Access-Control-Allow-Origin"] == ORIGIN
    assert "Origin" in rejected.vary
    untrusted = get(a, headers={"Origin": "https://untrusted.example"})
    assert_problem(untrusted, 429, "rate_limited")
    assert "Access-Control-Allow-Origin" not in untrusted.headers


def test_concurrent_workers_cannot_each_spend_a_full_quota(integration_app):
    apps = [limited_app(5), limited_app(5)]

    def hit(index):
        return apps[index % 2].test_client().get("/api/v1/tags?limit=0").status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses = list(pool.map(hit, range(12)))
    assert statuses.count(422) == 5 and statuses.count(429) == 7


@pytest.mark.parametrize(
    "path",
    [
        "/articles?limit=0",
        "/categories?limit=0",
        "/tags?limit=0",
        "/publishers?limit=0",
        "/stories?limit=0",
        "/updates",
    ],
)
def test_every_news_namespace_uses_the_public_budget(integration_app, path):
    client = limited_app(1).test_client()
    assert get(client, "/api/v1" + path).status_code == 422
    assert_problem(get(client, "/api/v1" + path), 429, "rate_limited")
    head = client.head("/api/v1" + path)
    assert head.status_code == 429 and head.data == b""
    assert head.headers["Retry-After"].isdigit()


@pytest.mark.parametrize(
    "path",
    ["/api/v1/tags/not-a-route/asset.static", "/api/v1/tags/not-a-route/asset%0Aname"],
)
def test_invalid_paths_cannot_bypass_rate_limits(integration_app, path):
    client = limited_app(1).test_client()
    assert get(client, path).status_code == 404
    assert_problem(get(client, path), 429, "rate_limited")


def test_actual_default_is_120_and_invalid_news_paths_count(integration_app):
    app = create_app("testing", {"RATELIMIT_ENABLED": True})
    client = app.test_client()
    # No SQL or response-cache work is needed to reject malformed arguments.
    for index in range(120):
        if index % 3 == 2:
            assert client.post("/api/v1/tags").status_code == 405
        elif index % 3 == 1:
            response = get(client, "/api/v1/tags/not/a/route")
            assert response.status_code == 404
        else:
            assert get(client).status_code == 422
    assert_problem(get(client), 429, "rate_limited")


def test_peer_identity_ignores_forwarded_headers_and_separates_ips(integration_app):
    client = limited_app(1).test_client()
    peer = {"REMOTE_ADDR": "192.0.2.1"}
    assert get(client, environ_overrides=peer).status_code == 422
    response = get(
        client,
        environ_overrides=peer,
        headers={
            "X-Forwarded-For": "192.0.2.2",
            "X-Real-IP": "192.0.2.3",
            "Forwarded": 'for="192.0.2.4"',
        },
    )
    assert_problem(response, 429, "rate_limited")
    assert get(client, environ_overrides={"REMOTE_ADDR": "192.0.2.2"}).status_code == 422
    # IPv4-mapped IPv6 and IPv4 use one quota.
    assert_problem(
        get(client, environ_overrides={"REMOTE_ADDR": "::ffff:192.0.2.1"}), 429, "rate_limited"
    )


def test_window_expiry_restores_the_shared_budget(integration_app):
    app = limited_app(1)
    client = app.test_client()
    assert get(client).status_code == 422
    assert_problem(get(client), 429, "rate_limited")
    keys = redis_client.client.keys("LIMITS:LIMITER/public:rate_limits:v1/*")
    assert len(keys) == 1
    assert 0 < redis_client.client.ttl(keys[0]) <= 60
    # Expire this real Redis window deterministically, without a minute-long sleep.
    redis_client.client.pexpire(keys[0], 0)
    assert get(client).status_code == 422
    assert_problem(get(limited_app(1).test_client()), 429, "rate_limited")


def test_cached_and_conditional_reads_still_consume_quota(integration_app):
    create_tag(slug="abuja")
    db.session.commit()
    app = limited_app(4)
    client = app.test_client()
    first = get(client, "/api/v1/tags/abuja")
    assert first.status_code == 200 and "ETag" in first.headers

    def no_sql(*args, **kwargs):
        pytest.fail("A warm metadata read queried PostgreSQL")

    with app.app_context():
        engine = db.engine
    event.listen(engine, "before_cursor_execute", no_sql)
    try:
        assert get(client, "/api/v1/tags/abuja").status_code == 200
        headers = {"If-None-Match": first.headers["ETag"], "Origin": ORIGIN}
        unchanged = get(client, "/api/v1/tags/abuja", headers=headers)
        assert unchanged.status_code == 304 and unchanged.data == b""
        assert unchanged.headers["Access-Control-Allow-Origin"] == ORIGIN
        assert "Origin" in unchanged.vary
        untrusted = get(
            client,
            "/api/v1/tags/abuja",
            headers={"If-None-Match": first.headers["ETag"], "Origin": "https://untrusted.example"},
        )
        assert untrusted.status_code == 304
        assert "Access-Control-Allow-Origin" not in untrusted.headers
        assert_problem(get(client, "/api/v1/tags/abuja", headers=headers), 429, "rate_limited")
    finally:
        event.remove(engine, "before_cursor_execute", no_sql)


@pytest.mark.parametrize("operation", ["incr", "get_expiry"])
def test_limiter_outages_fail_closed_and_recover(integration_app, monkeypatch, operation):
    app = limited_app(1)
    client = app.test_client()
    if operation == "get_expiry":
        assert get(client).status_code == 422
    # Exercise the library's storage exception wrapper, including failure while
    # calculating Retry-After after a breach. Use Redis errors, not fake success.
    storage = app.extensions["public_limiter"].storage
    assert isinstance(storage, RedisStorage)

    def offline(*args, **kwargs):
        raise RedisConnectionError("simulated limiter outage")

    with monkeypatch.context() as patch:
        patch.setattr(
            storage.get_connection(), "evalsha" if operation == "incr" else "ttl", offline
        )
        for _ in range(2):
            failed = get(client, headers={"Origin": ORIGIN})
            assert_problem(failed, 503, "service_unavailable")
            assert failed.headers["Retry-After"] == "5"
            assert failed.headers["Access-Control-Allow-Origin"] == ORIGIN
    if operation == "incr":
        assert get(client).status_code == 422
    assert_problem(get(client), 429, "rate_limited")


def test_exempt_paths_work_during_limiter_outage(
    integration_app, healthy_dependencies, monkeypatch
):
    app = limited_app(1)
    client = app.test_client()

    def offline(*args, **kwargs):
        pytest.fail("Exempt traffic contacted the limiter")

    monkeypatch.setattr(app.extensions["public_limiter"].storage, "incr", offline)
    for path in ("/api/v1/health", "/api/v1/health/ready", "/api/v1/openapi.json", "/docs"):
        assert client.get(path).status_code == 200
    preflight = client.options(
        "/api/v1/tags", headers={"Origin": ORIGIN, "Access-Control-Request-Method": "GET"}
    )
    assert (
        preflight.status_code == 200 and preflight.headers["Access-Control-Allow-Origin"] == ORIGIN
    )
    for method in ("get", "options"):
        response = getattr(client, method)(
            "/api/v1/admin/auth/not-registered", headers={"Origin": ORIGIN}
        )
        assert response.status_code == 404
        assert "Access-Control-Allow-Origin" not in response.headers
    app.config["ADMIN_ORIGIN"] = ORIGIN
    for method, expected in [("get", 405), ("options", 200)]:
        response = getattr(client, method)("/api/v1/admin/auth/login", headers={"Origin": ORIGIN})
        assert response.status_code == expected
        assert "Access-Control-Allow-Origin" not in response.headers


def test_limiter_backends_remain_owned_by_their_app(integration_app, monkeypatch):
    first, second = limited_app(1), limited_app(1)
    storage = first.extensions["public_limiter"].storage
    assert storage is not second.extensions["public_limiter"].storage

    def offline(*args, **kwargs):
        raise RedisConnectionError("one app client is unavailable")

    monkeypatch.setattr(storage.get_connection(), "evalsha", offline)
    assert_problem(get(first.test_client()), 503, "service_unavailable")
    assert get(second.test_client()).status_code == 422


def test_unreachable_redis_cannot_admit_news(integration_app):
    # The disposable backend-test container has no Redis listener on loopback.
    app = create_app("testing", {"RATELIMIT_ENABLED": True, "REDIS_URL": "redis://127.0.0.1:1/15"})
    client = app.test_client()
    for _ in range(2):
        response = get(client)
        assert_problem(response, 503, "service_unavailable")
        assert response.headers["Retry-After"] == "5"


def test_rate_limit_contract_is_documented_for_all_news_operations(integration_app):
    spec = limited_app().test_client().get("/api/v1/openapi.json").json
    for path, operations in spec["paths"].items():
        if "/health" in path:
            assert "429" not in operations["get"]["responses"]
            continue
        responses = operations["get"]["responses"]
        for status in ("429", "503"):
            assert responses[status]["headers"]["Retry-After"]["schema"]["type"] == "integer"
            assert "application/problem+json" in responses[status]["content"]
    # Keep examples serializable and free from response objects/exception details.
    json.dumps(spec)
