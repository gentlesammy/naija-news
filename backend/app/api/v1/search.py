"""Protected public search; matching and ranked navigation belong to the service."""

from typing import Any

from flask_smorest import Blueprint

from app.schemas.cache import NO_STORE_HEADERS, PUBLIC_CACHE_HEADERS, RETRY_PROBLEM_HEADERS
from app.schemas.common import ProblemSchema
from app.schemas.search import SearchListSchema, SearchQuerySchema
from app.services import search as service

blp = Blueprint("search", __name__, url_prefix="/search", description="Ranked article search.")


@blp.route("", methods=["GET"])
@blp.arguments(SearchQuerySchema, location="query")
@blp.alt_response(
    400,
    schema=ProblemSchema,
    content_type="application/problem+json",
    description="Invalid search query or invalid/expired cursor; restart expired navigation",
    headers=NO_STORE_HEADERS,
)
@blp.alt_response(
    404,
    schema=ProblemSchema,
    content_type="application/problem+json",
    description="Category or active publisher filter not found",
    headers=NO_STORE_HEADERS,
)
@blp.alt_response(
    422,
    schema=ProblemSchema,
    content_type="application/problem+json",
    description="Unknown/repeated parameters or invalid filter/limit",
    headers=NO_STORE_HEADERS,
)
@blp.alt_response(
    429,
    schema=ProblemSchema,
    content_type="application/problem+json",
    description=(
        "Shared news quota (120/minute) or dedicated search quota (30/minute) "
        "exceeded per socket IP; invalid, HEAD and conditional requests count"
    ),
    headers=RETRY_PROBLEM_HEADERS,
)
@blp.alt_response(
    503,
    schema=ProblemSchema,
    content_type="application/problem+json",
    description="Search/snapshot/limiter unavailable or capacity exceeded; retry after 5 seconds",
    headers=RETRY_PROBLEM_HEADERS,
)
@blp.alt_response(
    304, description="Unchanged search representation; no body", headers=PUBLIC_CACHE_HEADERS
)
@blp.response(200, SearchListSchema, headers=PUBLIC_CACHE_HEADERS)
def list_resources(query: dict[str, Any]) -> dict[str, Any]:
    """Search titles/summaries using phrases, OR and -exclusions, with accent folding.

    Category and publisher combine with AND. Ranked cursors expire after 60 seconds;
    remove the cursor to restart. Weak validators retain original Age and expiry,
    bounded by the next five-second ranking epoch and snapshot deadline.
    """
    return service.list_search(**query)
