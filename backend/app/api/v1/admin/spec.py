"""Optional runtime JSON spec, guarded exactly like owner management reads."""

from typing import Any

from flask import current_app
from flask_smorest import Blueprint

from app.services.admin_security import requires, requires_step_up

blp = Blueprint("admin_spec", __name__, url_prefix="/api/v1/admin")


@blp.route("/openapi.json", methods=["GET"])
@requires("admin.docs")
@requires_step_up
@blp.doc(security=[{"AdminSession": []}], **{"x-permission": "admin.docs", "x-step-up": True})
@blp.response(200)
def spec() -> dict[str, Any]:
    return dict(current_app.extensions["admin_openapi"])
