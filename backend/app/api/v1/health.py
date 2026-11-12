"""Health endpoints: liveness and dependency readiness."""

from typing import Any

from flask_smorest import Blueprint

from app.schemas.cache import NO_STORE_HEADERS
from app.schemas.health import LivenessSchema, ReadinessProblemSchema, ReadinessSchema
from app.services import health as health_service

blp = Blueprint(
    "health",
    __name__,
    url_prefix="/health",
    description="Service liveness and readiness probes.",
)


@blp.route("")
@blp.response(200, LivenessSchema, headers=NO_STORE_HEADERS)
def liveness() -> dict[str, Any]:
    """Return a success envelope without checking dependencies."""
    return health_service.liveness()


@blp.route("/ready")
@blp.response(200, ReadinessSchema, headers=NO_STORE_HEADERS)
@blp.alt_response(
    503,
    schema=ReadinessProblemSchema,
    content_type="application/problem+json",
    description="A dependency is unavailable",
    headers=NO_STORE_HEADERS,
)
def readiness() -> dict[str, Any]:
    """Return a success envelope, or problem+json with per-dependency checks."""
    return health_service.readiness()
