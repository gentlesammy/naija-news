"""Public arrival polling; every polling response bypasses caches."""

from typing import Any

from flask import Response
from flask_smorest import Blueprint

from app.schemas.cache import NO_STORE_HEADERS, RETRY_PROBLEM_HEADERS
from app.schemas.common import ProblemSchema
from app.schemas.updates import UpdatesQuerySchema, UpdatesSchema
from app.services import updates as service

blp = Blueprint(
    "updates", __name__, url_prefix="/updates", description="New public headline counts."
)


@blp.after_request
def prevent_caching(response: Response) -> Response:
    response.headers["Cache-Control"] = "no-store"
    return response


@blp.route("", methods=["GET"])
@blp.arguments(UpdatesQuerySchema, location="query")
@blp.alt_response(
    400,
    schema=ProblemSchema,
    content_type="application/problem+json",
    description="Invalid, expired, or reset version; restart with since=initial",
    headers=NO_STORE_HEADERS,
)
@blp.alt_response(
    422,
    schema=ProblemSchema,
    content_type="application/problem+json",
    description="Missing or invalid query arguments",
    headers=NO_STORE_HEADERS,
)
@blp.alt_response(
    503,
    schema=ProblemSchema,
    content_type="application/problem+json",
    description="Public read dependency or limiter unavailable; retry shortly",
    headers=RETRY_PROBLEM_HEADERS,
)
@blp.alt_response(
    429,
    schema=ProblemSchema,
    content_type="application/problem+json",
    description="Shared public quota exceeded (120 requests/minute per socket IP)",
    headers=RETRY_PROBLEM_HEADERS,
)
@blp.response(
    200,
    UpdatesSchema,
    headers=NO_STORE_HEADERS,
)
def poll(query: dict[str, Any]) -> dict[str, Any]:
    return service.poll_updates(**query)
