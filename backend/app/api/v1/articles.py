"""Public articles routes; validation and serialization surround one service call."""

from typing import Any

from flask_smorest import Blueprint

from app.schemas.articles import ArticleDetailSchema, ArticleListSchema, ArticleQuerySchema
from app.schemas.common import ProblemSchema
from app.schemas.public import IDPathSchema, QuerySchema
from app.services import articles as service

blp = Blueprint("articles", __name__, url_prefix="/articles", description="Public articles.")


@blp.route("", methods=["GET"])
@blp.arguments(ArticleQuerySchema, location="query")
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
@blp.response(200, ArticleListSchema)
def list_resources(query: dict[str, Any]) -> dict[str, Any]:
    return service.list_public_articles(**query)


@blp.route("/<id>", methods=["GET"])
@blp.arguments(IDPathSchema, location="path", as_kwargs=True)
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
@blp.response(200, ArticleDetailSchema)
def detail_resource(_query: dict[str, Any], id: int) -> dict[str, Any]:
    return service.get_public_article_detail(id)
