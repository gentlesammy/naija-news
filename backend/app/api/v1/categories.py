"""Public categories routes; validation and serialization surround one service call."""

from typing import Any

from flask_smorest import Blueprint

from app.schemas.categories import CategoryListSchema, CategoryQuerySchema
from app.schemas.common import ProblemSchema
from app.services import categories as service

blp = Blueprint("categories", __name__, url_prefix="/categories", description="Public categories.")


@blp.route("", methods=["GET"])
@blp.arguments(CategoryQuerySchema, location="query")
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
@blp.response(200, CategoryListSchema)
def list_resources(query: dict[str, Any]) -> dict[str, Any]:
    return service.list_public_categories(**query)
