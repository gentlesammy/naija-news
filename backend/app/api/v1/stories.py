"""Public stories routes; validation and serialization surround one service call."""

from typing import Any

from flask_smorest import Blueprint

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
    description="Snapshot unavailable",
    headers={
        "Retry-After": {"schema": {"type": "integer"}, "description": "Retry delay in seconds"}
    },
)
@blp.response(200, StoryListSchema)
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
    description="Snapshot unavailable",
    headers={
        "Retry-After": {"schema": {"type": "integer"}, "description": "Retry delay in seconds"}
    },
)
@blp.response(200, StoryDetailSchema)
def detail_resource(query: dict[str, Any], id: int) -> dict[str, Any]:
    return service.get_public_story_detail(id, **query)
