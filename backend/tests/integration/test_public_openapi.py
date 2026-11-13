"""Real PostgreSQL/Redis HTTP responses agree with the shipped OpenAPI contract."""

from datetime import UTC, datetime

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import event

from app import create_app
from app.core import response_cache
from app.core.cache import invalidate_after_commit
from app.extensions import db, redis_client
from app.models.articles import ArticleCategory, ArticleTag
from app.services.arrivals import register_public_arrivals
from tests.contracts import validate_response
from tests.factories import create_article, create_category, create_tag

pytestmark = pytest.mark.integration
OPERATIONS = (
    "articles-list",
    "articles-detail",
    "categories",
    "tags-list",
    "tags-detail",
    "publishers-list",
    "publishers-detail",
    "stories-list",
    "stories-detail",
    "updates",
    "liveness",
    "readiness",
)
NEWS_OPERATIONS = OPERATIONS[:9]


@pytest.fixture(autouse=True)
def isolated(integration_app, clean_database, monkeypatch):
    redis_client.client.flushdb()
    now = float(int(datetime.now(UTC).timestamp()) // 5 * 5)
    monkeypatch.setattr(response_cache, "now", lambda: now)
    yield
    redis_client.client.flushdb()


@pytest.fixture
def paths(integration_app):
    category = create_category(slug="politics")
    tag = create_tag(slug="abuja")
    article = create_article()
    publisher = article.publisher
    db.session.add(ArticleCategory(article_id=article.id, category_id=category.id))
    db.session.add(ArticleTag(article_id=article.id, tag_id=tag.id))
    register_public_arrivals([article.id])
    invalidate_after_commit(["global"])
    values = {
        "articles-list": ("/articles", "/articles"),
        "articles-detail": (f"/articles/{article.id}", "/articles/{id}"),
        "categories": ("/categories", "/categories"),
        "tags-list": ("/tags", "/tags"),
        "tags-detail": ("/tags/abuja", "/tags/{slug}"),
        "publishers-list": ("/publishers", "/publishers"),
        "publishers-detail": (f"/publishers/{publisher.slug}", "/publishers/{slug}"),
        "stories-list": ("/stories", "/stories"),
        "stories-detail": (f"/stories/{article.story_cluster_id}", "/stories/{id}"),
        "updates": ("/updates?since=initial", "/updates"),
        "liveness": ("/health", "/health"),
        "readiness": ("/health/ready", "/health/ready"),
    }
    db.session.commit()
    return {
        key: ("/api/v1" + path, "/api/v1" + template) for key, (path, template) in values.items()
    }


@pytest.mark.parametrize("operation", OPERATIONS)
def test_runtime_success_matches_openapi(integration_app, paths, operation):
    path, template = paths[operation]
    response = integration_app.test_client().get(path)
    assert response.status_code == 200, response.json
    validate_response(response, template)


@pytest.mark.parametrize("operation", NEWS_OPERATIONS)
def test_head_and_304_match_openapi_protocol(integration_app, paths, operation):
    path, template = paths[operation]
    client = integration_app.test_client()
    body = client.get(path)
    assert body.status_code == 200 and body.headers["ETag"].startswith('W/"')
    head = client.head(path)
    assert head.status_code == 200 and head.headers["ETag"] == body.headers["ETag"]
    assert int(head.headers["Content-Length"]) == len(body.data)
    validate_response(head, template)
    unchanged = client.get(
        path, headers={"If-None-Match": body.headers["ETag"], "Origin": "http://localhost:3000"}
    )
    assert unchanged.status_code == 304
    assert unchanged.headers["Access-Control-Allow-Origin"] == "http://localhost:3000"
    assert "Origin" in unchanged.vary and unchanged.headers["X-Request-ID"]
    validate_response(unchanged, template)


@pytest.mark.parametrize("operation", OPERATIONS[9:])
def test_uncacheable_head_matches_openapi_protocol(integration_app, paths, operation):
    path, template = paths[operation]
    response = integration_app.test_client().head(path)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert "ETag" not in response.headers
    validate_response(response, template)


@pytest.mark.parametrize("dependency", ["database", "redis"])
def test_readiness_problem_matches_openapi(integration_app, monkeypatch, dependency):
    from app.services import health

    monkeypatch.setattr(
        health,
        "check_" + dependency,
        lambda: {"status": "down", "latency_ms": None, "error": "ConnectionError"},
    )
    response = integration_app.test_client().get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json["checks"][dependency]["status"] == "down"
    validate_response(response, "/api/v1/health/ready")


@pytest.mark.parametrize(
    ("path", "template", "status"),
    [
        ("/articles?cursor=invalid", "/articles", 400),
        ("/articles?limit=101", "/articles", 422),
        ("/articles?limit=1&limit=1", "/articles", 422),
        ("/articles?unknown=value", "/articles", 422),
        ("/tags/missing", "/tags/{slug}", 404),
        ("/updates?since=invalid", "/updates", 400),
    ],
    ids=["cursor", "limit", "repeated", "unknown", "missing", "update-version"],
)
def test_runtime_problems_match_openapi(integration_app, path, template, status):
    response = integration_app.test_client().get("/api/v1" + path)
    assert response.status_code == status, response.json
    assert response.mimetype == "application/problem+json"
    assert response.headers["Cache-Control"] == "no-store"
    validate_response(response, "/api/v1" + template)


@pytest.mark.parametrize("failure", ["quota", "storage"])
def test_security_problems_match_openapi(integration_app, monkeypatch, failure):
    app = create_app("testing", {"RATELIMIT_ENABLED": True, "PUBLIC_RATE_LIMIT_PER_MINUTE": 1})
    client = app.test_client()
    if failure == "quota":
        assert client.get("/api/v1/tags?limit=0").status_code == 422
        status = 429
    else:

        def offline(*args, **kwargs):
            raise RedisConnectionError("synthetic limiter outage")

        monkeypatch.setattr(
            app.extensions["public_limiter"].storage.get_connection(), "evalsha", offline
        )
        status = 503
    response = client.get("/api/v1/tags?limit=0")
    assert response.status_code == status
    assert response.headers["Retry-After"].isdigit()
    assert response.headers["Cache-Control"] == "no-store"
    validate_response(response, "/api/v1/tags")


def test_public_page_query_count_does_not_grow_with_limit(integration_app):
    first = create_article()
    articles = [first] + [
        create_article(
            publisher=first.publisher, feed=first.feed, story_cluster=first.story_cluster
        )
        for _ in range(100)
    ]
    register_public_arrivals([a.id for a in articles])
    invalidate_after_commit(["global"])
    db.session.commit()
    statements = []

    def observe(conn, cursor, statement, parameters, context, executemany):
        assert statement.lstrip().upper().startswith(("SELECT", "WITH"))
        statements.append(statement)

    event.listen(db.engine, "before_cursor_execute", observe)
    try:
        counts = []
        for limit in (1, 100):
            statements.clear()
            response = integration_app.test_client().get(f"/api/v1/articles?limit={limit}")
            assert response.status_code == 200 and len(response.json["data"]) == limit
            validate_response(response, "/api/v1/articles")
            counts.append(len(statements))
        assert counts == [5, 5]
    finally:
        event.remove(db.engine, "before_cursor_execute", observe)
