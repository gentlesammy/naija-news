"""The real search HTTP slice, Redis quotas and committed OpenAPI contract."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from app import create_app
from app.core import response_cache
from app.extensions import db, redis_client
from app.models.articles import ArticleCategory
from tests.contracts import validate_response
from tests.factories import create_article, create_category
from tests.integration.conftest import IsolatedHTTPClient

pytestmark = pytest.mark.integration
PATH = "/api/v1/search"
ORIGIN = "http://localhost:3000"


@pytest.fixture(autouse=True)
def isolated(integration_app, clean_database, monkeypatch):
    redis_client.client.flushdb()
    stamp = float(int(datetime.now(UTC).timestamp()) // 5 * 5)
    monkeypatch.setattr(response_cache, "now", lambda: stamp)
    yield
    db.session.remove()
    redis_client.client.flushdb()


def limited_app(shared=120, dedicated=30):
    app = create_app(
        "testing",
        {
            "RATELIMIT_ENABLED": True,
            "PUBLIC_RATE_LIMIT_PER_MINUTE": shared,
            "SEARCH_RATE_LIMIT_PER_MINUTE": dedicated,
        },
    )
    app.test_client_class = IsolatedHTTPClient
    return app


def assert_problem(response, status, code):
    assert response.status_code == status, response.json
    assert response.mimetype == "application/problem+json"
    assert response.json["status"] == status and response.json["code"] == code
    assert response.json["request_id"] == response.headers["X-Request-ID"]
    assert response.headers["Cache-Control"] == "no-store"
    assert "ETag" not in response.headers
    validate_response(response, PATH)


@pytest.fixture
def articles(integration_app):
    category = create_category(slug="politics")
    now = datetime.now(UTC)
    titles = ["Tinubu fuel subsidy Ọ̀yọ́", "Fuel subsidy talks", "Fuel subsidy petrol"]
    first = create_article(title=titles[0], published_at=now)
    rows = [first] + [
        create_article(
            publisher=first.publisher,
            feed=first.feed,
            story_cluster=first.story_cluster,
            title=title,
            published_at=now,
        )
        for title in titles[1:]
    ]
    db.session.add(ArticleCategory(article_id=first.id, category_id=category.id))
    values = [a.id for a in rows], first.publisher.slug
    db.session.commit()
    return values


@pytest.mark.parametrize(
    "query,indexes",
    [
        ({"q": "Oyo"}, [0]),
        ({"q": '"fuel subsidy" -petrol'}, [0, 1]),
        ({"q": "Tinubu", "category": "politics"}, [0]),
        ({"q": "nomatchingword"}, []),
        ({"q": "é" * 2}, []),
        ({"q": "x" * 200}, []),
    ],
)
def test_http_matching_filters_and_no_matches(integration_app, articles, query, indexes):
    ids, publisher = articles
    response = (
        limited_app()
        .test_client()
        .get(PATH, query_string={**query, "publisher": publisher}, headers={"Origin": ORIGIN})
    )
    assert response.status_code == 200, response.json
    assert {a["id"] for a in response.json["data"]} == {ids[i] for i in indexes}
    assert response.json["meta"] == {"next_cursor": None, "has_more": False}
    assert response.headers["Cache-Control"].startswith("public, max-age=")
    assert "ETag" in response.headers and response.headers["Age"] == "0"
    assert response.headers["Access-Control-Allow-Origin"] == ORIGIN
    assert "Origin" in response.vary
    assert all(a["image"] is None and "score" not in a for a in response.json["data"])
    validate_response(response, PATH)


def test_http_navigation_and_bodyless_head(integration_app, articles):
    ids, _ = articles
    client = limited_app(dedicated=5).test_client()
    first = client.get(PATH, query_string={"q": "fuel", "limit": 1})
    assert first.status_code == 200 and first.json["meta"]["has_more"]
    cursor = first.json["meta"]["next_cursor"]
    second = client.get(PATH, query_string={"q": "fuel", "cursor": cursor, "limit": 100})
    assert second.status_code == 200
    assert {a["id"] for a in first.json["data"] + second.json["data"]} == set(ids)
    assert second.json["meta"] == {"next_cursor": None, "has_more": False}
    for response in (first, second):
        validate_response(response, PATH)
    head = client.head(PATH + "?q=fuel&limit=1")
    assert head.status_code == 200 and head.data == b""
    assert int(head.headers["Content-Length"]) == len(first.data)
    assert head.headers["Cache-Control"].startswith("public, max-age=") and "ETag" in head.headers
    validate_response(head, PATH)
    conditional = client.get(PATH + "?q=fuel", headers={"If-None-Match": "*"})
    assert conditional.status_code == 304
    validate_response(conditional, PATH)
    assert client.head(PATH + "?q=fuel").status_code == 200
    rejected = client.head(PATH + "?q=fuel")
    assert rejected.status_code == 429 and rejected.data == b""
    assert rejected.headers["Retry-After"].isdigit()
    validate_response(rejected, PATH)


@pytest.mark.parametrize(
    "query,status,code",
    [
        ([], 400, "invalid_search_query"),
        ([("q", "")], 400, "invalid_search_query"),
        ([("q", "   ")], 400, "invalid_search_query"),
        ([("q", "x")], 400, "invalid_search_query"),
        ([("q", "x" * 201)], 400, "invalid_search_query"),
        ([("q", "\x00Tinubu")], 400, "invalid_search_query"),
        ([("q", "!!!")], 400, "invalid_search_query"),
        ([("q", "-Tinubu")], 400, "invalid_search_query"),
        ([("q", "Tinubu OR -fuel")], 400, "invalid_search_query"),
        ([("q", "Tinubu"), ("q", "fuel")], 422, "validation_failed"),
        ([("q", "Tinubu"), ("tag", "abuja")], 422, "validation_failed"),
        ([("q", "Tinubu"), ("limit", "101")], 422, "validation_failed"),
        ([("q", "Tinubu"), ("category", "UPPER")], 422, "validation_failed"),
        ([("q", "Tinubu"), ("category", "missing")], 404, "not_found"),
        ([("q", "Tinubu"), ("publisher", "missing")], 404, "not_found"),
        ([("q", "Tinubu"), ("cursor", "bad")], 400, "invalid_cursor"),
    ],
)
def test_http_problems_match_committed_contract(integration_app, query, status, code):
    client = limited_app(dedicated=1).test_client()
    assert_problem(client.get(PATH, query_string=query), status, code)
    # Rejection must precede validation and matching even for the same bad input.
    assert_problem(client.get(PATH, query_string=query), 429, "rate_limited")


def test_default_dedicated_quota_is_shared_across_apps(integration_app):
    clients = [limited_app().test_client(), limited_app().test_client()]
    for index in range(30):
        assert clients[index % 2].get(PATH).status_code == 400
    rejected = clients[1].get(PATH + "?q=Tinubu", headers={"Origin": ORIGIN})
    assert_problem(rejected, 429, "rate_limited")
    assert 1 <= int(rejected.headers["Retry-After"]) <= 60
    assert rejected.headers["Access-Control-Allow-Origin"] == ORIGIN
    # Ordinary publisher/tag reads do not consume the dedicated search budget.
    assert clients[0].get("/api/v1/publishers?limit=0").status_code == 422
    assert clients[0].get("/api/v1/tags?limit=0").status_code == 422


def test_search_and_other_news_share_the_general_budget(integration_app):
    clients = [limited_app(shared=3).test_client(), limited_app(shared=3).test_client()]
    assert clients[0].get("/api/v1/articles?limit=0").status_code == 422
    assert clients[1].get(PATH).status_code == 400
    assert clients[0].get("/api/v1/publishers?limit=0").status_code == 422
    assert_problem(clients[1].get(PATH), 429, "rate_limited")
    assert clients[0].get("/api/v1/tags?limit=0").status_code == 429


def test_equal_numeric_quotas_have_independent_scopes(integration_app):
    client = limited_app(shared=2, dedicated=2).test_client()
    # A single request must not increment the same Redis key twice.
    assert client.get(PATH).status_code == 400
    assert client.get(PATH).status_code == 400
    assert_problem(client.get(PATH), 429, "rate_limited")


def test_dedicated_window_expiry_restores_admission(integration_app):
    client = limited_app(dedicated=1).test_client()
    assert client.get(PATH).status_code == 400
    assert_problem(client.get(PATH), 429, "rate_limited")
    keys = redis_client.client.keys("LIMITS:LIMITER/public:rate_limits:v1/*/search/*")
    assert len(keys) == 1
    assert 0 < redis_client.client.ttl(keys[0]) <= 60
    redis_client.client.pexpire(keys[0], 0)
    assert limited_app(dedicated=1).test_client().get(PATH).status_code == 400


def test_concurrent_apps_share_one_dedicated_budget(integration_app):
    apps = [limited_app(dedicated=5), limited_app(dedicated=5)]

    def hit(index):
        return apps[index % 2].test_client().get(PATH).status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses = list(pool.map(hit, range(12)))
    assert statuses.count(400) == 5 and statuses.count(429) == 7


def test_search_identity_ignores_forwarded_headers(integration_app):
    client = limited_app(dedicated=1).test_client()
    peer = {"REMOTE_ADDR": "192.0.2.1"}
    assert client.get(PATH, environ_overrides=peer).status_code == 400
    rejected = client.get(
        PATH,
        environ_overrides={"REMOTE_ADDR": "::ffff:192.0.2.1"},
        headers={"X-Forwarded-For": "192.0.2.2", "X-Real-IP": "192.0.2.3"},
    )
    assert_problem(rejected, 429, "rate_limited")
    assert client.get(PATH, environ_overrides={"REMOTE_ADDR": "192.0.2.2"}).status_code == 400


@pytest.mark.parametrize("operation", ["incr", "get_expiry"])
def test_search_limiter_outage_fails_closed_before_service(integration_app, monkeypatch, operation):
    from app.services import search

    app = limited_app(dedicated=1)
    client = app.test_client()
    if operation == "get_expiry":
        assert client.get(PATH).status_code == 400
    storage = app.extensions["public_limiter"].storage

    def offline(*args, **kwargs):
        raise RedisConnectionError("synthetic limiter failure")

    def forbidden(**kwargs):
        pytest.fail("Limiter failure reached the search service")

    with monkeypatch.context() as patch:
        patch.setattr(search, "list_search", forbidden)
        patch.setattr(
            storage.get_connection(), "evalsha" if operation == "incr" else "ttl", offline
        )
        for _ in range(2):
            response = client.get(PATH + "?q=Tinubu", headers={"Origin": ORIGIN})
            assert_problem(response, 503, "service_unavailable")
            assert response.headers["Retry-After"] == "5"
            assert response.headers["Access-Control-Allow-Origin"] == ORIGIN
    if operation == "incr":
        assert client.get(PATH).status_code == 400
    assert_problem(client.get(PATH), 429, "rate_limited")


def test_snapshot_outage_is_distinct_from_limiter_outage(integration_app, monkeypatch):
    from app.services import search_navigation

    client = limited_app().test_client()
    first = client.get(PATH + "?q=Tinubu&limit=1")
    assert first.status_code == 200

    def offline(*args, **kwargs):
        raise RedisConnectionError("synthetic snapshot failure")

    monkeypatch.setattr(search_navigation, "read_versions", offline)
    response = client.get(PATH + "?q=Tinubu")
    assert_problem(response, 503, "service_unavailable")
    assert response.headers["Retry-After"] == "5"


@pytest.mark.parametrize("failure", ["query", "tampered", "expired", "evicted", "storage"])
def test_http_continuation_requires_explicit_restart(
    integration_app, articles, monkeypatch, failure
):
    from app.services import search_navigation as nav

    client = limited_app().test_client()
    first = client.get(PATH + "?q=fuel&limit=1")
    assert first.status_code == 200 and first.json["meta"]["has_more"]
    query = {"q": "fuel", "cursor": first.json["meta"]["next_cursor"]}
    if failure == "query":
        query["q"] = "Tinubu"
    elif failure == "tampered":
        token = query["cursor"]
        query["cursor"] = ("A" if token[0] != "A" else "B") + token[1:]
    elif failure == "expired":
        expired = datetime.now(UTC) + timedelta(seconds=61)
        monkeypatch.setattr(nav, "_now", lambda: expired)
    elif failure == "evicted":
        # This Redis belongs only to the disposable test project.
        redis_client.client.flushdb()
    else:

        def offline(*args, **kwargs):
            raise RedisConnectionError("synthetic snapshot failure")

        monkeypatch.setattr(nav, "read_versions", offline)
    assert_problem(client.get(PATH, query_string=query), 400, "invalid_cursor")


def test_limiter_outage_wins_over_invalid_continuation(integration_app, monkeypatch):
    app = limited_app()

    def offline(*args, **kwargs):
        raise RedisConnectionError("synthetic limiter failure")

    monkeypatch.setattr(
        app.extensions["public_limiter"].storage.get_connection(), "evalsha", offline
    )
    response = app.test_client().get(PATH + "?q=Tinubu&cursor=bad")
    assert_problem(response, 503, "service_unavailable")
    assert response.headers["Retry-After"] == "5"


def test_search_options_remains_exempt_during_limiter_outage(integration_app, monkeypatch):
    app = limited_app(dedicated=1)

    def forbidden(*args, **kwargs):
        pytest.fail("Preflight attempted to use Redis limiting")

    monkeypatch.setattr(app.extensions["public_limiter"].storage, "incr", forbidden)
    response = app.test_client().options(
        PATH, headers={"Origin": ORIGIN, "Access-Control-Request-Method": "GET"}
    )
    assert response.status_code == 200 and response.data == b""
    assert response.headers["Access-Control-Allow-Origin"] == ORIGIN
    assert "GET" in response.headers["Access-Control-Allow-Methods"]


@pytest.mark.parametrize("path", [PATH + "/not-a-route/asset.static", PATH + "/line%0Abreak"])
def test_invalid_search_namespace_paths_are_protected(integration_app, path):
    client = limited_app(dedicated=1).test_client()
    assert client.get(path).status_code == 404
    assert_problem(client.get(path), 429, "rate_limited")


@pytest.mark.parametrize(
    "path,origin,allowed",
    [
        (PATH, ORIGIN, True),
        (PATH, "https://untrusted.example", False),
        (PATH, ORIGIN + ".evil", False),
        ("/api/v1/search-extra", ORIGIN, False),
        ("/api/v1/admin/search", ORIGIN, False),
    ],
)
def test_search_cors_is_exact_and_excludes_admin(integration_app, path, origin, allowed):
    response = limited_app().test_client().get(path, headers={"Origin": origin})
    assert ("Access-Control-Allow-Origin" in response.headers) == allowed
    assert "Access-Control-Allow-Credentials" not in response.headers


def test_search_write_methods_do_not_receive_cors(integration_app):
    client = limited_app(dedicated=1).test_client()
    response = client.post(PATH, headers={"Origin": ORIGIN})
    assert response.status_code == 405
    assert "Access-Control-Allow-Origin" not in response.headers
    # Invalid methods still consume the namespace's quota.
    assert_problem(client.get(PATH), 429, "rate_limited")
