"""Public publishers routes; validation and serialization surround one service call."""

from typing import Any

from flask_smorest import Blueprint

from app.schemas.cache import PUBLIC_CACHE_HEADERS, RETRY_PROBLEM_HEADERS
from app.schemas.common import ProblemSchema
from app.schemas.public import QuerySchema, SlugPathSchema
from app.schemas.publishers import (
    PublisherDetailSchema,
    PublisherListQuerySchema,
    PublisherListSchema,
)
from app.services import publishers as service

blp = Blueprint("publishers", __name__, url_prefix="/publishers", description="Public publishers.")


@blp.route("", methods=["GET"])
@blp.arguments(PublisherListQuerySchema, location="query")
@blp.alt_response(
    400,
    schema=ProblemSchema,
    content_type="application/problem+json",
    description="Invalid publisher query or invalid/expired cursor",
)
@blp.alt_response(
    404,
    schema=ProblemSchema,
    content_type="application/problem+json",
    description="Resource or filter not found",
)
@blp.alt_response(
    422,
    schema=ProblemSchema,
    content_type="application/problem+json",
    description="Invalid request arguments",
)
@blp.alt_response(
    503,
    schema=ProblemSchema,
    content_type="application/problem+json",
    description="Public read dependency or limiter unavailable; retry shortly",
    headers=RETRY_PROBLEM_HEADERS,
)
@blp.alt_response(
    304,
    description="Unchanged publisher representation; no body and original freshness retained",
    headers=PUBLIC_CACHE_HEADERS,
)
@blp.alt_response(
    429,
    schema=ProblemSchema,
    content_type="application/problem+json",
    description="Shared news quota (120/minute) or query-mode search quota (30/minute) exceeded",
    headers=RETRY_PROBLEM_HEADERS,
)
@blp.response(200, PublisherListSchema, headers=PUBLIC_CACHE_HEADERS)
def list_resources(query: dict[str, Any]) -> dict[str, Any]:
    """List active publishers; q enables literal prefix matching and bounded fuzzy fallback.

    Without q, existing discovery order, cursors and validators are preserved.
    Query mode shares the dedicated search quota. Its validators preserve original
    Age and freshness, bounded by the original 60-second snapshot deadline.
    """
    return service.list_public_publishers(**query)


@blp.route("/<slug>", methods=["GET"])
@blp.arguments(SlugPathSchema, location="path", as_kwargs=True)
@blp.arguments(QuerySchema, location="query")
@blp.alt_response(
    400,
    schema=ProblemSchema,
    content_type="application/problem+json",
    description="Invalid or expired cursor",
)
@blp.alt_response(
    404,
    schema=ProblemSchema,
    content_type="application/problem+json",
    description="Resource or filter not found",
)
@blp.alt_response(
    422,
    schema=ProblemSchema,
    content_type="application/problem+json",
    description="Invalid request arguments",
)
@blp.alt_response(
    503,
    schema=ProblemSchema,
    content_type="application/problem+json",
    description="Public read dependency or limiter unavailable; retry shortly",
    headers=RETRY_PROBLEM_HEADERS,
)
@blp.alt_response(
    304,
    description="Unchanged public representation; no response body",
    headers=PUBLIC_CACHE_HEADERS,
)
@blp.alt_response(
    429,
    schema=ProblemSchema,
    content_type="application/problem+json",
    description="Shared public quota exceeded (120 requests/minute per socket IP)",
    headers=RETRY_PROBLEM_HEADERS,
)
@blp.response(200, PublisherDetailSchema, headers=PUBLIC_CACHE_HEADERS)
def detail_resource(_query: dict[str, Any], slug: str) -> dict[str, Any]:
    return service.get_public_publisher_detail(slug)
