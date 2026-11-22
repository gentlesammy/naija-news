"""Pre-auth CSRF bootstrap; credential endpoints arrive in Stage 8a.6."""

from typing import Any

from flask import g, request
from flask_smorest import Blueprint

from app.api.v1.admin.contracts import operation, result
from app.schemas import admin as schemas
from app.schemas.admin import AdminCsrfSchema
from app.schemas.cache import NO_STORE_HEADERS, RETRY_PROBLEM_HEADERS
from app.schemas.common import ProblemSchema
from app.services import admin_accounts as accounts
from app.services import admin_security as service
from app.services import sessions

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


@blp.route("/login", methods=["POST"])
@operation(blp, "auth.password", schemas.AdminChallengeSchema)
@blp.arguments(schemas.AdminLoginSchema, error_status_code=400)
def login(values: dict[str, Any]) -> dict[str, Any]:
    return result(
        accounts.login(**values, context=g.admin_preauth, audit=service.request_context())
    )


@blp.route("/totp", methods=["POST"])
@operation(blp, "auth.complete", schemas.AdminIdentitySchema)
@blp.arguments(schemas.AdminCodeSchema, error_status_code=400)
def totp(values: dict[str, Any]) -> dict[str, Any]:
    return result(accounts.complete(values["code"], g.admin_preauth, service.request_context()))


@blp.route("/enrolment/start", methods=["POST"])
@operation(blp, "invite.accept", schemas.AdminChallengeSchema)
@blp.arguments(schemas.AdminStartSchema, error_status_code=400)
def start(values: dict[str, Any]) -> dict[str, Any]:
    return result(
        accounts.start_enrolment(**values, context=g.admin_preauth, audit=service.request_context())
    )


@blp.route("/enrolment/confirm", methods=["POST"])
@operation(blp, "auth.enrol", schemas.AdminCodesSchema)
@blp.arguments(schemas.AdminCodeSchema, error_status_code=400)
def confirm(values: dict[str, Any]) -> dict[str, Any]:
    return result(
        accounts.confirm_enrolment(values["code"], g.admin_preauth, service.request_context())
    )


@blp.route("/recovery", methods=["POST"])
@operation(blp, "auth.recover", schemas.AdminChallengeSchema)
@blp.arguments(schemas.AdminRecoverSchema, error_status_code=400)
def recovery(values: dict[str, Any]) -> dict[str, Any]:
    return result(
        accounts.recover(**values, context=g.admin_preauth, audit=service.request_context())
    )


@blp.route("/me", methods=["GET"])
@operation(blp, "account.read_self", schemas.AdminIdentitySchema)
@blp.arguments(schemas.AdminEmptyMetaSchema, location="query", error_status_code=400)
def me(_values: dict[str, Any]) -> dict[str, Any]:
    return result(accounts.me(g.admin_principal))


@blp.route("/logout", methods=["POST"])
@operation(blp, "session.logout_self", schemas.AdminEmptySchema)
@blp.arguments(schemas.AdminEmptyMetaSchema, error_status_code=400)
def logout(_values: dict[str, Any]) -> dict[str, Any]:
    return result(
        accounts.logout(
            request.cookies.get(sessions.SESSION_COOKIE), g.admin_preauth, service.request_context()
        )
    )


@blp.route("/step-up", methods=["POST"])
@operation(blp, "account.step_up", schemas.AdminStepSchema)
@blp.arguments(schemas.AdminCodeSchema, error_status_code=400)
def step_up(values: dict[str, Any]) -> dict[str, Any]:
    return result(accounts.step_up(g.admin_principal, values["code"], service.request_context()))


@blp.route("/password", methods=["POST"])
@operation(blp, "account.change_password", schemas.AdminEmptySchema)
@blp.arguments(schemas.AdminPasswordSchema, error_status_code=400)
def password(values: dict[str, Any]) -> dict[str, Any]:
    return result(
        accounts.change_password(g.admin_principal, **values, audit=service.request_context())
    )


@blp.route("/recovery-codes", methods=["POST"])
@operation(blp, "account.recovery_codes", schemas.AdminCodesSchema)
@blp.arguments(schemas.AdminEmptyMetaSchema, error_status_code=400)
def codes(_values: dict[str, Any]) -> dict[str, Any]:
    return result(accounts.regenerate_codes(g.admin_principal, service.request_context()))


@blp.route("/sessions", methods=["GET"])
@operation(blp, "session.list_self", schemas.AdminSessionListSchema)
@blp.arguments(schemas.AdminEmptyMetaSchema, location="query", error_status_code=400)
def list_sessions(_values: dict[str, Any]) -> dict[str, Any]:
    return sessions.list_sessions(g.admin_principal)


@blp.route("/sessions/<uuid:handle>", methods=["DELETE"])
@operation(blp, "session.revoke_self", schemas.AdminEmptySchema)
@blp.arguments(schemas.AdminEmptyMetaSchema, error_status_code=400)
def revoke_session(_values: dict[str, Any], handle: Any) -> dict[str, Any]:
    sessions.revoke(g.admin_principal, str(handle), service.request_context())
    return result(accounts.Transition({}, clear=str(handle) == g.admin_principal.handle))
