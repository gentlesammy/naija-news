"""Public request validation and nested response allowlists."""

from datetime import UTC, datetime

import pytest
from marshmallow import ValidationError
from werkzeug.datastructures import MultiDict

from app.core.pagination import MAX_ID
from app.schemas.articles import ArticleDetailSchema, ArticleListSchema, ArticleQuerySchema
from app.schemas.categories import CategoryListSchema
from app.schemas.public import IDPathSchema, SlugPathSchema, UTCDateTime
from app.schemas.publishers import PublisherDetailSchema, PublisherListSchema
from app.schemas.stories import StoryDetailSchema, StoryListSchema, StoryQuerySchema
from app.schemas.tags import TagDetailSchema, TagListSchema, TagQuerySchema
from app.schemas.updates import UpdatesQuerySchema, UpdatesSchema


@pytest.mark.parametrize("value", [0, -1, 101, 1000, True, 1.5, "1.0", "", "1e2"])
def test_invalid_limits(value):
    with pytest.raises(ValidationError):
        ArticleQuerySchema().load({"limit": value})


def test_limit_defaults_and_boundaries():
    assert ArticleQuerySchema().load({}) == {"limit": 20}
    for limit in ("1", "100"):
        assert ArticleQuerySchema().load({"limit": limit}) == {"limit": int(limit)}


@pytest.mark.parametrize("value", [0, -1, True, 1.2, "1.2", MAX_ID + 1, "9" * 1000, "\u0661"])
def test_invalid_ids(value):
    with pytest.raises(ValidationError):
        IDPathSchema().load({"id": value})


def test_id_upper_boundary():
    assert IDPathSchema().load({"id": str(MAX_ID)}) == {"id": MAX_ID}


@pytest.mark.parametrize("value", ["", "a" * 101, "UPPER", "a/b", " a", "news\n", "a--b"])
def test_invalid_slugs(value):
    with pytest.raises(ValidationError):
        SlugPathSchema().load({"slug": value})


def test_filters_and_aware_since_normalize_to_utc():
    result = ArticleQuerySchema().load(
        {
            "category": "politics",
            "tag": "abuja",
            "publisher": "daily-trust",
            "since": "2026-11-09T13:00:00+01:00",
        }
    )
    assert result["since"] == datetime(2026, 11, 9, 12, tzinfo=UTC)
    assert UTCDateTime().serialize("since", result) == "2026-11-09T12:00:00Z"


@pytest.mark.parametrize("value", ["2026-11-09T12:00:00", "tomorrow", "2026-99-09T12:00:00Z"])
def test_since_requires_valid_aware_timestamp(value):
    with pytest.raises(ValidationError):
        ArticleQuerySchema().load({"since": value})


@pytest.mark.parametrize("query", [{"kind": "regex"}, {"q": ""}, {"q": "a" * 101}])
def test_tag_query_bounds(query):
    with pytest.raises(ValidationError):
        TagQuerySchema().load(query)


@pytest.mark.parametrize("kind", ["person", "place", "organisation", "topic"])
def test_tag_kinds_and_literal_query(kind):
    assert TagQuerySchema().load({"kind": kind, "q": "%_.*"})["q"] == "%_.*"


@pytest.mark.parametrize(
    "query",
    [
        MultiDict([("limit", "20"), ("limit", "20")]),
        MultiDict([("category", "news"), ("category", "politics")]),
        {"sort": "random"},
    ],
)
def test_repeated_and_unknown_query_keys(query):
    with pytest.raises(ValidationError):
        ArticleQuerySchema().load(query)


def test_story_query_does_not_accept_article_only_filters():
    with pytest.raises(ValidationError):
        StoryQuerySchema().load({"publisher": "punch"})


@pytest.fixture
def article():
    return {
        "id": 1,
        "title": "Headline",
        "summary": None,
        "url": "https://example.com/news",
        "published_at": datetime(2026, 11, 9, tzinfo=UTC),
        "publisher": {
            "id": 1,
            "slug": "outlet",
            "name": "Outlet",
            "website_url": "https://example.com",
            "logo_url": "https://origin/logo.jpg",
            "allowed_domains": ["internal.example"],
            "feeds": [{"url": "private-feed"}],
        },
        "categories": [{"id": 2, "slug": "news", "name": "News", "keyword_rules": ["secret"]}],
        "tags": [
            {
                "id": 3,
                "slug": "abuja",
                "name": "Abuja",
                "kind": "place",
                "aliases": ["internal-alias"],
                "is_active": True,
            }
        ],
        "story_id": 4,
        "image": {"source_url": "https://origin/image.jpg"},
        "feed_id": 7,
        "flags": {"held": True},
        "review_reason": "secret",
        "fetch_error": "private",
        "content_hash": "private",
    }


def test_article_allowlist_applies_recursively_and_media_is_null(article):
    result = ArticleDetailSchema().dump({"data": article, "meta": {"secret": "hidden"}})
    assert set(result["data"]) == {
        "id",
        "title",
        "summary",
        "url",
        "published_at",
        "publisher",
        "categories",
        "tags",
        "story_id",
        "image",
    }
    assert set(result["data"]["publisher"]) == {"id", "slug", "name", "website_url"}
    assert set(result["data"]["categories"][0]) == {"id", "slug", "name"}
    assert set(result["data"]["tags"][0]) == {"id", "slug", "name", "kind"}
    assert result["data"]["image"] is None
    assert result["data"]["published_at"].endswith("Z")
    assert result["meta"] == {}
    del article["image"]
    assert ArticleDetailSchema().dump({"data": article, "meta": {}})["data"]["image"] is None


@pytest.mark.parametrize(
    "schema",
    [ArticleListSchema, StoryListSchema, CategoryListSchema, TagListSchema, PublisherListSchema],
)
def test_empty_page_envelopes(schema):
    body = {"data": [], "meta": {"next_cursor": None, "has_more": False}}
    if schema is ArticleListSchema:
        body["meta"]["updates_version"] = "example-baseline"
    assert schema().load(body) == body
    assert schema().dump(body) == body


def test_nested_story_and_reference_envelopes(article):
    public_article = ArticleDetailSchema().dump({"data": article})["data"]
    story = {
        "id": 4,
        "lead_article": public_article,
        "publisher_count": 1,
        "score": 1.0,
        "last_updated_at": "2026-11-09T00:00:00Z",
        "other_outlets": [],
        "articles": [public_article],
    }
    body = {"data": story, "meta": {"next_cursor": None, "has_more": False}}
    assert StoryDetailSchema().dump(StoryDetailSchema().load(body)) == body
    for schema, resource in [
        (PublisherDetailSchema, public_article["publisher"]),
        (TagDetailSchema, public_article["tags"][0]),
    ]:
        assert schema().load({"data": resource, "meta": {}})["data"] == resource


def test_updates_contract_is_an_opaque_version_and_nonnegative_count():
    assert UpdatesQuerySchema().load({"since": "opaque:v1"}) == {"since": "opaque:v1"}
    for query in ({}, {"since": ""}, {"since": "x" * 4097}):
        with pytest.raises(ValidationError):
            UpdatesQuerySchema().load(query)
    for count in (-1, True, 1.5):
        with pytest.raises(ValidationError):
            UpdatesSchema().load({"data": {"version": "v1", "new_count": count}, "meta": {}})
    body = {"data": {"version": "opaque:v2", "new_count": 0}, "meta": {}}
    assert UpdatesSchema().load(body) == body
