"""Pre-auth CSRF bootstrap; credential endpoints arrive in Stage 8a.6."""

from typing import Any

from flask_smorest import Blueprint

from app.schemas.admin import AdminCsrfSchema
from app.schemas.cache import NO_STORE_HEADERS, RETRY_PROBLEM_HEADERS
from app.schemas.common import ProblemSchema
from app.services import admin_security as service

blp = Blueprint(
    "admin_auth",
    __name__,
    url_prefix="/api/v1/admin/auth",
    description="Same-origin administrative authentication context.",
)


@blp.route("/csrf", methods=["GET"])
@service.requires("auth.bootstrap")
@blp.doc(security=[], **{"x-permission": "auth.bootstrap", "x-step-up": False})
@blp.alt_response(
    400, schema=ProblemSchema, content_type="application/problem+json", headers=NO_STORE_HEADERS
)
@blp.alt_response(
    401, schema=ProblemSchema, content_type="application/problem+json", headers=NO_STORE_HEADERS
)
@blp.alt_response(
    403, schema=ProblemSchema, content_type="application/problem+json", headers=NO_STORE_HEADERS
)
@blp.alt_response(
    429,
    schema=ProblemSchema,
    content_type="application/problem+json",
    headers=RETRY_PROBLEM_HEADERS,
)
@blp.alt_response(
    503,
    schema=ProblemSchema,
    content_type="application/problem+json",
    headers=RETRY_PROBLEM_HEADERS,
)
@blp.response(200, AdminCsrfSchema, headers=NO_STORE_HEADERS)
def csrf() -> dict[str, Any]:
    """Obtain an in-memory synchronizer token; HEAD never allocates a context."""
    return service.bootstrap_csrf()
