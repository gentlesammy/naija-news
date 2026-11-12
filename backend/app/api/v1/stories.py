"""Public stories routes; validation and serialization surround one service call."""

from typing import Any

from flask_smorest import Blueprint

from app.schemas.cache import PUBLIC_CACHE_HEADERS, RETRY_PROBLEM_HEADERS
from app.schemas.common import ProblemSchema
from app.schemas.public import IDPathSchema
from app.schemas.stories import (
    StoryDetailSchema,
    StoryListSchema,
    StoryMembersQuerySchema,
    StoryQuerySchema,
)
from app.services import stories as service

blp = Blueprint("stories", __name__, url_prefix="/stories", description="Public stories.")


@blp.route("", methods=["GET"])
@blp.arguments(StoryQuerySchema, location="query")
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
@blp.response(200, StoryListSchema, headers=PUBLIC_CACHE_HEADERS)
def list_resources(query: dict[str, Any]) -> dict[str, Any]:
    return service.list_public_stories(**query)


@blp.route("/<id>", methods=["GET"])
@blp.arguments(IDPathSchema, location="path", as_kwargs=True)
@blp.arguments(StoryMembersQuerySchema, location="query")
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
@blp.response(200, StoryDetailSchema, headers=PUBLIC_CACHE_HEADERS)
def detail_resource(query: dict[str, Any], id: int) -> dict[str, Any]:
    return service.get_public_story_detail(id, **query)
