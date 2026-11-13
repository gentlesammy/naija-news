"""Search text boundaries, validation precedence and future query-mode contracts."""

import unicodedata

import pytest
from marshmallow import ValidationError
from werkzeug.datastructures import MultiDict

from app.core.pagination import MAX_CURSOR_LENGTH
from app.core.search import normalize_query, query_identity
from app.errors import InvalidCursor, InvalidPublisherQuery, InvalidSearchQuery
from app.schemas.publishers import (
    PublisherListQuerySchema,
    PublisherQuerySchema,
    PublisherSearchQuerySchema,
)
from app.schemas.search import SearchListSchema, SearchQuerySchema
from app.schemas.tags import TagQuerySchema


@pytest.mark.parametrize(
    "schema,error",
    [
        (SearchQuerySchema, InvalidSearchQuery),
        (PublisherSearchQuerySchema, InvalidPublisherQuery),
    ],
)
@pytest.mark.parametrize(
    "value", [None, "", " ", "x", "x" * 201, 42, True, [], "ab\x00", "\vab", "ab\x7f", "ab\ud800"]
)
def test_invalid_query_text(schema, error, value):
    with pytest.raises(error):
        schema().load({"q": value})


@pytest.mark.parametrize(
    "schema,error",
    [
        (SearchQuerySchema, InvalidSearchQuery),
        (PublisherSearchQuerySchema, InvalidPublisherQuery),
    ],
)
def test_missing_query_is_a_query_problem(schema, error):
    with pytest.raises(error):
        schema().load({})


@pytest.mark.parametrize(
    "value", ["ab", "x" * 200, "📰🗞", '"fuel  subsidy" -petrol OR Oyo', "%_\\", "!!!", "-Tinubu"]
)
def test_valid_text_preserves_search_syntax(value):
    assert SearchQuerySchema().load({"q": value}) == {"q": value, "limit": 20}


def test_normalization_counts_nfc_before_length_and_preserves_spaces():
    assert normalize_query(" \t" + unicodedata.normalize("NFD", "Ọ̀yọ́") + "\r\n") == "Ọ̀yọ́"
    assert normalize_query("Oyo\t\n\u00a0State") == "Oyo   State"
    assert normalize_query(unicodedata.normalize("NFD", "é" * 200)) == "é" * 200
    with pytest.raises(InvalidSearchQuery):
        normalize_query("e\u0301")  # One NFC code point, not two.


@pytest.mark.parametrize(
    "query",
    [
        {"q": "", "limit": "0"},
        {"q": "", "category": "UPPER"},
        {"q": "", "publisher": "x/y"},
        {"q": "", "unknown": "x"},
        MultiDict([("q", ""), ("q", "Tinubu")]),
        MultiDict([("q", "Tinubu"), ("limit", "20"), ("limit", "20")]),
        MultiDict([("q", "Tinubu"), ("cursor", "bad"), ("cursor", "bad")]),
    ],
)
def test_structural_errors_precede_text_and_cursor_errors(query):
    with pytest.raises(ValidationError):
        SearchQuerySchema().load(query)


def test_text_errors_precede_cursor_errors_and_do_not_mutate_input():
    query = MultiDict([("q", "x"), ("cursor", "bad")])
    with pytest.raises(InvalidSearchQuery):
        SearchQuerySchema().load(query)
    assert query.getlist("q") == ["x"]


@pytest.mark.parametrize("cursor", ["bad", "x" * (MAX_CURSOR_LENGTH + 1), "", None, 42])
def test_invalid_cursor_syntax_is_400(cursor):
    with pytest.raises(InvalidCursor):
        SearchQuerySchema().load({"q": "Tinubu", "cursor": cursor})


def test_limits_and_filters():
    for limit in ("1", "100"):
        assert SearchQuerySchema().load({"q": "Oyo", "limit": limit})["limit"] == int(limit)
    for limit in (0, -1, 101, 1000, True, 1.5, "1e2"):
        with pytest.raises(ValidationError):
            SearchQuerySchema().load({"q": "Oyo", "limit": limit})
    assert (
        SearchQuerySchema().load({"q": "Oyo", "category": "politics", "publisher": "daily-trust"})[
            "publisher"
        ]
        == "daily-trust"
    )


def test_publisher_modes_and_tag_behavior_remain_separate():
    assert PublisherQuerySchema().load({}) == {"limit": 20}
    with pytest.raises(ValidationError):
        PublisherQuerySchema().load({"q": "Punch"})
    assert PublisherSearchQuerySchema().load({"q": " Punch "}) == {"q": "Punch", "limit": 20}
    with pytest.raises(ValidationError):
        PublisherSearchQuerySchema().load({"q": "Punch", "category": "politics"})
    assert TagQuerySchema().load({"q": "x"})["q"] == "x"
    with pytest.raises(ValidationError):
        TagQuerySchema().load({"q": "x" * 101})


def test_publisher_list_selects_query_mode_only_by_presence():
    assert PublisherListQuerySchema().load({}) == {"limit": 20}
    assert PublisherListQuerySchema().load({"q": " Ọ̀yọ́ ", "limit": "1"}) == {
        "q": unicodedata.normalize("NFC", "Ọ̀yọ́"),
        "limit": 1,
    }
    for value in ("", " ", "x", "x" * 201):
        with pytest.raises(InvalidPublisherQuery):
            PublisherListQuerySchema().load({"q": value})


@pytest.mark.parametrize(
    "query",
    [
        MultiDict([("q", "Punch"), ("q", "Punch")]),
        {"q": "", "limit": "0"},
        {"q": "", "unknown": "x"},
        {"unknown": "x"},
    ],
)
def test_publisher_list_retains_structural_error_precedence(query):
    with pytest.raises(ValidationError):
        PublisherListQuerySchema().load(query)


def test_query_identity_is_bounded_versioned_and_preserves_variants():
    a = query_identity('"fuel subsidy" -petrol')
    assert len(a) == 64 and a == query_identity('"fuel subsidy" -petrol')
    assert a != query_identity("fuel subsidy -petrol")
    assert query_identity("Tinubu") != query_identity("-Tinubu")
    assert query_identity("x" * 4096)
    with pytest.raises(InvalidSearchQuery):
        query_identity("x" * 4097)
    with pytest.raises(InvalidPublisherQuery):
        query_identity("📰" * 1025, error=InvalidPublisherQuery)


def test_query_identity_tracks_normalization_version(monkeypatch):
    from app.core import search

    previous = query_identity("Oyo")
    monkeypatch.setattr(search, "NORMALIZATION_VERSION", "search_fold_v2")
    assert query_identity("Oyo") != previous


@pytest.mark.parametrize("value", ["", " ", "\ud800"])
def test_folded_identity_rejects_empty_or_invalid_text(value):
    with pytest.raises(InvalidSearchQuery):
        query_identity(value)


def test_search_envelope_has_only_page_metadata():
    body = {"data": [], "meta": {"next_cursor": None, "has_more": False}}
    assert SearchListSchema().load(body) == body
    assert SearchListSchema().dump({**body, "score": 99}) == body


def test_search_results_allowlist_nested_data_and_null_media():
    body = {
        "data": [
            {
                "id": 1,
                "title": "Headline",
                "feed_id": 2,
                "search_vector": "private",
                "score": 9,
                "image": {"source_url": "https://origin.example/image.jpg"},
                "publisher": {
                    "id": 3,
                    "slug": "outlet",
                    "name": "Outlet",
                    "allowed_domains": ["private"],
                },
                "tags": [
                    {"id": 4, "slug": "oyo", "name": "Oyo", "kind": "place", "aliases": ["secret"]}
                ],
            }
        ],
        "meta": {"has_more": False, "next_cursor": None, "updates_version": "private"},
    }
    result = SearchListSchema().dump(body)
    assert set(result["data"][0]) == {"id", "title", "image", "publisher", "tags"}
    assert result["data"][0]["image"] is None
    assert "allowed_domains" not in result["data"][0]["publisher"]
    assert "aliases" not in result["data"][0]["tags"][0]
    assert "updates_version" not in result["meta"]
