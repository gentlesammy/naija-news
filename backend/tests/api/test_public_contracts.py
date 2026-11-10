"""Exercise schema errors through Smorest without registering unfinished public APIs."""

from datetime import UTC, datetime, timedelta

import pytest
from flask_smorest import Blueprint

from app.core.pagination import Cursor, decode_cursor, encode_cursor
from app.errors import ValidationFailed
from app.extensions import api
from app.schemas.articles import ArticleListSchema, ArticleQuerySchema

NOW = datetime(2026, 11, 9, tzinfo=UTC)
OPTIONS = dict(
    endpoint="articles.list",
    sort="published_desc",
    filters={},
    secret="test-only-cursor-secret",  # noqa: S106 - signing fixture, never a credential.
    now=NOW,
)


@pytest.fixture
def contract_client(app):
    blp = Blueprint("contract_test", __name__, url_prefix="/_test/contracts")

    @blp.get("/articles")
    @blp.arguments(ArticleQuerySchema, location="query")
    @blp.response(200, ArticleListSchema)
    def articles(query):
        if "cursor" in query:
            decode_cursor(query["cursor"], **OPTIONS)
        return {
            "data": [],
            "meta": {"next_cursor": None, "has_more": False, "updates_version": "example-baseline"},
        }

    @blp.get("/validation-failed")
    def validation_failed():
        raise ValidationFailed("Existing domain validation")

    api.register_blueprint(blp)
    return app.test_client()


@pytest.mark.parametrize(
    "query",
    [
        "limit=0",
        "limit=-1",
        "limit=1000",
        "limit=1.5",
        "limit=20&limit=20",
        "unknown=x",
        "category=news&category=politics",
        "since=2026-11-09T00:00:00",
        "category=UPPER",
        "sort=random",
    ],
)
def test_query_rejection_through_webargs(contract_client, query):
    response = contract_client.get("/_test/contracts/articles?" + query)
    assert response.status_code == 422
    assert response.mimetype == "application/problem+json"
    assert response.json["status"] == 422


@pytest.mark.parametrize("cursor", ["invalid", "x" * 4097, ""])
def test_malformed_cursor_is_400_with_request_id(contract_client, cursor):
    response = contract_client.get(
        "/_test/contracts/articles",
        query_string={"cursor": cursor},
        headers={"X-Request-ID": "stage-4-request"},
    )
    assert response.status_code == 400
    assert response.mimetype == "application/problem+json"
    assert response.json["status"] == 400
    assert response.json["code"] == "invalid_cursor"
    assert response.json["request_id"] == response.headers["X-Request-ID"] == "stage-4-request"


@pytest.mark.parametrize(
    "options", [{"endpoint": "stories.list"}, {"now": NOW - timedelta(minutes=10)}]
)
def test_mismatched_and_expired_cursor_http_errors(contract_client, options):
    encode_options = OPTIONS | options
    cursor = encode_cursor(
        Cursor((NOW.isoformat(), 1), encode_options["now"] + timedelta(minutes=5)), **encode_options
    )
    response = contract_client.get("/_test/contracts/articles", query_string={"cursor": cursor})
    assert response.status_code == 400
    assert response.json["code"] == "invalid_cursor"


def test_success_envelope_and_existing_validation_status(contract_client):
    response = contract_client.get("/_test/contracts/articles?limit=100")
    assert response.status_code == 200
    assert response.json == {
        "data": [],
        "meta": {"next_cursor": None, "has_more": False, "updates_version": "example-baseline"},
    }
    response = contract_client.get("/_test/contracts/validation-failed")
    assert response.status_code == 422
