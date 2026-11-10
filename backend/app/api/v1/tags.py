"""Public tags routes; validation and serialization surround one service call."""

from typing import Any

from flask_smorest import Blueprint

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
    description="Snapshot unavailable",
    headers={
        "Retry-After": {"schema": {"type": "integer"}, "description": "Retry delay in seconds"}
    },
)
@blp.response(200, TagListSchema)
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
    description="Snapshot unavailable",
    headers={
        "Retry-After": {"schema": {"type": "integer"}, "description": "Retry delay in seconds"}
    },
)
@blp.response(200, TagDetailSchema)
def detail_resource(_query: dict[str, Any], slug: str) -> dict[str, Any]:
    return service.get_public_tag_detail(slug)
