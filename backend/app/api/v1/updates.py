"""Public arrival polling; every polling response bypasses caches."""

from typing import Any

from flask import Response
from flask_smorest import Blueprint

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
)
@blp.alt_response(
    422,
    schema=ProblemSchema,
    content_type="application/problem+json",
    description="Missing or invalid query arguments",
)
@blp.alt_response(
    503,
    schema=ProblemSchema,
    content_type="application/problem+json",
    description="Public read state unavailable",
)
@blp.response(
    200,
    UpdatesSchema,
    headers={
        "Cache-Control": {
            "schema": {"type": "string", "enum": ["no-store"]},
            "description": "Polling is never cached",
        }
    },
)
def poll(query: dict[str, Any]) -> dict[str, Any]:
    return service.poll_updates(**query)
