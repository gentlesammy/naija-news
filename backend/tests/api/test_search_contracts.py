"""HTTP parsing contracts, including the thin registered public search route."""

import pytest
from flask_smorest import Blueprint

from app.errors import InvalidSearchQuery
from app.extensions import api
from app.schemas.publishers import PublisherSearchQuerySchema
from app.schemas.search import SearchListSchema, SearchQuerySchema


@pytest.fixture
def query_client(app):
    blp = Blueprint("search_contract_test", __name__, url_prefix="/_test/search-contracts")

    @blp.get("/search")
    @blp.arguments(SearchQuerySchema, location="query")
    @blp.response(200, SearchListSchema)
    def search(query):
        return {"data": [], "meta": {"next_cursor": None, "has_more": False}}

    @blp.get("/publishers")
    @blp.arguments(PublisherSearchQuerySchema, location="query")
    def publishers(query):
        return {"data": query, "meta": {}}

    api.register_blueprint(blp)
    return app.test_client()


@pytest.mark.parametrize(
    "query,status,code",
    [
        ([], 400, "invalid_search_query"),
        ([("q", "")], 400, "invalid_search_query"),
        ([("q", "x"), ("cursor", "bad")], 400, "invalid_search_query"),
        ([("q", "x"), ("limit", "0")], 422, "validation_failed"),
        ([("q", "x"), ("category", "UPPER")], 422, "validation_failed"),
        ([("q", "x"), ("unknown", "x")], 422, "validation_failed"),
        ([("q", "x"), ("q", "Tinubu")], 422, "validation_failed"),
        ([("q", "Tinubu"), ("cursor", "bad")], 400, "invalid_cursor"),
        ([("q", "Tinubu"), ("cursor", "x" * 4097)], 400, "invalid_cursor"),
    ],
)
def test_http_query_problem_precedence(query_client, query, status, code):
    response = query_client.get("/_test/search-contracts/search", query_string=query)
    assert response.status_code == status
    assert response.mimetype == "application/problem+json"
    assert response.json["status"] == status
    assert response.json["code"] == code
    assert response.json["request_id"] == response.headers["X-Request-ID"]


def test_publisher_query_error_is_distinct_and_normalizes(query_client):
    response = query_client.get("/_test/search-contracts/publishers?q=x")
    assert response.status_code == 400
    assert response.json["code"] == "invalid_publisher_query"
    response = query_client.get("/_test/search-contracts/publishers", query_string={"q": " Punch "})
    assert response.json["data"] == {"q": "Punch", "limit": 20}


def test_search_envelope_and_registered_route(query_client, monkeypatch):
    from app.services import search

    response = query_client.get("/_test/search-contracts/search?q=Tinubu")
    assert response.json == {"data": [], "meta": {"next_cursor": None, "has_more": False}}
    calls = []

    def list_search(**query):
        calls.append(query)
        return {"data": [], "meta": {"next_cursor": None, "has_more": False}}

    monkeypatch.setattr(search, "list_search", list_search)
    response = query_client.get(
        "/api/v1/search", query_string={"q": " Ti\u0301nubu ", "category": "politics"}
    )
    assert response.json == {"data": [], "meta": {"next_cursor": None, "has_more": False}}
    assert calls == [{"q": "Tínubu", "category": "politics", "limit": 20}]
    assert response.headers["Cache-Control"] == "no-store"
    assert "ETag" not in response.headers


def test_query_error_retains_public_no_store_policy(app):
    @app.get("/api/v1/_test/search-query-error")
    def fail():
        raise InvalidSearchQuery("Query contains no searchable text.")

    response = app.test_client().get("/api/v1/_test/search-query-error")
    assert response.status_code == 400
    assert response.headers["Cache-Control"] == "no-store"
    assert "ETag" not in response.headers
