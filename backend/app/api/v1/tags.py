"""Public tags routes; validation and serialization surround one service call."""

from typing import Any

from flask_smorest import Blueprint

from app.schemas.cache import PUBLIC_CACHE_HEADERS, RETRY_PROBLEM_HEADERS
from app.schemas.common import ProblemSchema
from app.schemas.public import QuerySchema, SlugPathSchema
from app.schemas.tags import TagDetailSchema, TagListSchema, TagQuerySchema
from app.services import tags as service

blp = Blueprint("tags", __name__, url_prefix="/tags", description="Public tags.")


@blp.route("", methods=["GET"])
@blp.arguments(TagQuerySchema, location="query")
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
@blp.response(200, TagListSchema, headers=PUBLIC_CACHE_HEADERS)
def list_resources(query: dict[str, Any]) -> dict[str, Any]:
    return service.list_public_tags(**query)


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
@blp.response(200, TagDetailSchema, headers=PUBLIC_CACHE_HEADERS)
def detail_resource(_query: dict[str, Any], slug: str) -> dict[str, Any]:
    return service.get_public_tag_detail(slug)
