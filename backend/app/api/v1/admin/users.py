"""Owner management and narrowly scoped invite exchange."""

from typing import Any

from flask import g
from flask_smorest import Blueprint

from app.api.v1.admin.contracts import operation, result
from app.schemas import admin as schemas
from app.services import admin_accounts as accounts
from app.services import admin_security as security
from app.services import sessions

blp = Blueprint("admin_users", __name__, url_prefix="/api/v1/admin")


@blp.route("/invites/<token>/accept", methods=["POST"])
@operation(blp, "invite.accept", schemas.AdminChallengeSchema)
@blp.arguments(schemas.AdminAcceptSchema, error_status_code=400)
def accept(values: dict[str, Any], token: str) -> dict[str, Any]:
    return result(
        accounts.accept_invite(
            token, values["password"], g.admin_preauth, security.request_context()
        )
    )


@blp.route("/users", methods=["GET"])
@operation(blp, "admin.list", schemas.AdminUserListSchema)
@blp.arguments(schemas.AdminPageSchema, location="query", error_status_code=400)
def users(values: dict[str, Any]) -> dict[str, Any]:
    return accounts.list_accounts(
        g.admin_principal, invites=False, limit=values["limit"], cursor=values.get("cursor")
    )


@blp.route("/users/invites", methods=["GET"])
@operation(blp, "admin.list_invites", schemas.AdminInviteListSchema)
@blp.arguments(schemas.AdminPageSchema, location="query", error_status_code=400)
def invites(values: dict[str, Any]) -> dict[str, Any]:
    return accounts.list_accounts(
        g.admin_principal, invites=True, limit=values["limit"], cursor=values.get("cursor")
    )


@blp.route("/users/invites", methods=["POST"])
@operation(blp, "admin.invite", schemas.AdminTokenSchema)
@blp.arguments(schemas.AdminInviteInputSchema, error_status_code=400)
def invite(values: dict[str, Any]) -> dict[str, Any]:
    return result(accounts.invite(g.admin_principal, **values, audit=security.request_context()))


@blp.route("/users/invites/<int:invite_id>", methods=["DELETE"])
@operation(blp, "admin.revoke_invite", schemas.AdminEmptySchema)
@blp.arguments(schemas.AdminEmptyMetaSchema, error_status_code=400)
def revoke_invite(_values: dict[str, Any], invite_id: int) -> dict[str, Any]:
    return result(accounts.revoke_invite(g.admin_principal, invite_id, security.request_context()))


@blp.route("/users/<int:user_id>", methods=["PATCH"])
@operation(blp, "admin.manage", schemas.AdminTokenSchema)
@blp.arguments(schemas.AdminManageSchema, error_status_code=400)
def manage(values: dict[str, Any], user_id: int) -> dict[str, Any]:
    return result(accounts.manage(g.admin_principal, user_id, values, security.request_context()))


@blp.route("/users/<int:user_id>/sessions", methods=["GET"])
@operation(blp, "admin.list_sessions", schemas.AdminSessionListSchema)
@blp.arguments(schemas.AdminEmptyMetaSchema, location="query", error_status_code=400)
def list_sessions(_values: dict[str, Any], user_id: int) -> dict[str, Any]:
    return sessions.list_sessions(g.admin_principal, target_id=user_id)


@blp.route("/users/<int:user_id>/sessions/<uuid:handle>", methods=["DELETE"])
@operation(blp, "admin.revoke_session", schemas.AdminEmptySchema)
@blp.arguments(schemas.AdminEmptyMetaSchema, error_status_code=400)
def revoke_session(_values: dict[str, Any], user_id: int, handle: Any) -> dict[str, Any]:
    sessions.revoke(g.admin_principal, str(handle), security.request_context(), target_id=user_id)
    return result(accounts.Transition({}, clear=str(handle) == g.admin_principal.handle))
