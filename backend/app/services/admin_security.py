"""Default-deny admin policies, synchronizer contexts and distributed admission."""

from __future__ import annotations

import hashlib
import hmac
import math
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from ipaddress import ip_address
from typing import Any, TypeVar

from flask import Flask, Response, current_app, g, request
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.exceptions import BadRequest, RequestEntityTooLarge, UnsupportedMediaType

from app.core import admin_store
from app.core.admin_http import clear_session_cookie, session_cookie
from app.core.credentials import token_hash
from app.errors import AdminRateLimited, AdminUnavailable, Forbidden, Unauthorized
from app.extensions import db
from app.models.accounts import AdminChallenge, AdminUser
from app.services import sessions
from app.services.audit import AuditContext, record

PREFIX = "/api/v1/admin"
SELF = frozenset(
    {
        "account.read_self",
        "session.logout_self",
        "account.step_up",
        "session.list_self",
        "session.revoke_self",
        "account.change_password",
        "account.recovery_codes",
    }
)
OWNER = frozenset(
    {
        "admin.list",
        "admin.invite",
        "admin.list_invites",
        "admin.revoke_invite",
        "admin.manage",
        "admin.list_sessions",
        "admin.revoke_session",
        "admin.docs",
    }
)
ROLE_PERMISSIONS = {"viewer": SELF, "editor": SELF, "owner": SELF | OWNER}
STEP_UP = OWNER | {"account.change_password", "account.recovery_codes"}
PREAUTH = frozenset(
    {"auth.password", "auth.complete", "auth.enrol", "auth.recover", "invite.accept"}
)
KNOWN = SELF | OWNER | PREAUTH | {"auth.bootstrap"}
READS = frozenset(
    {
        "auth.bootstrap",
        "account.read_self",
        "session.list_self",
        "admin.list",
        "admin.list_invites",
        "admin.list_sessions",
        "admin.docs",
    }
)
MUTATIONS = KNOWN - READS
F = TypeVar("F", bound=Callable[..., Any])


def requires(permission: str) -> Callable[[F], F]:
    def decorate(function: F) -> F:
        if hasattr(function, "admin_permission"):
            raise RuntimeError("Each admin method must declare exactly one permission")
        setattr(function, "admin_permission", permission)  # noqa: B010 - typed callable metadata
        return function

    return decorate


def requires_step_up[T: Callable[..., Any]](function: T) -> T:
    setattr(function, "admin_step_up", True)  # noqa: B010 - typed callable metadata
    return function


def _view(app: Flask, rule: Any, method: str) -> Callable[..., Any] | None:
    function: Callable[..., Any] | None = app.view_functions[rule.endpoint]
    view_class = getattr(function, "view_class", None)
    if view_class is not None:
        function = getattr(view_class, method.lower(), None)
        if function is None and method == "HEAD":
            function = getattr(view_class, "get", None)
    return function


def _policy(function: Callable[..., Any] | None, method: str) -> str:
    permission = getattr(function, "admin_permission", None)
    if permission not in KNOWN:
        raise RuntimeError("Every admin method must declare a known @requires capability")
    if permission in STEP_UP and not getattr(function, "admin_step_up", False):
        raise RuntimeError("Sensitive admin capability must declare @requires_step_up")
    if (method in {"GET", "HEAD"} and permission not in READS) or (
        method not in {"GET", "HEAD"} and permission not in MUTATIONS
    ):
        raise RuntimeError("Admin capability does not match the registered method")
    return str(permission)


def validate_registration(app: Flask) -> None:
    for rule in app.url_map.iter_rules():
        admin_path = rule.rule == PREFIX or rule.rule.startswith(PREFIX + "/")
        admin_blueprint = rule.endpoint.split(".")[0].startswith("admin")
        if admin_path != admin_blueprint:
            raise RuntimeError("Admin views must use an admin blueprint and the admin namespace")
        if not admin_path:
            continue
        declared = set(rule.methods or ()) - {"OPTIONS"}
        if not declared:
            raise RuntimeError("Admin OPTIONS cannot be an unguarded standalone operation")
        for method in declared:
            _policy(_view(app, rule, method), method)
        if {"GET", "HEAD"} <= declared and _policy(_view(app, rule, "GET"), "GET") != _policy(
            _view(app, rule, "HEAD"), "HEAD"
        ):
            raise RuntimeError("HEAD must preserve the GET capability")
        if "OPTIONS" in (rule.methods or ()) and not getattr(
            rule, "provide_automatic_options", False
        ):
            raise RuntimeError("Admin OPTIONS must be automatic method metadata only")


def identity(value: str) -> str:
    normalized = value[:254].strip().lower()
    try:
        encoded = ("admin:v1:identity:" + normalized).encode()
    except UnicodeError:
        raise BadRequest("Invalid identity encoding.") from None
    return hmac.new(
        str(current_app.config["SECRET_KEY"]).encode(),
        encoded,
        hashlib.sha256,
    ).hexdigest()


def trusted_ip() -> str:
    try:
        peer = str(ip_address(request.remote_addr or ""))
    except ValueError:
        return "unknown"
    if peer in current_app.config["ADMIN_TRUSTED_INGRESS_PEERS"]:
        forwarded = request.headers.get("X-Admin-Client-IP")
        try:
            if not forwarded or forwarded != forwarded.strip() or "," in forwarded:
                raise ValueError("Ambiguous trusted client IP")
            return str(ip_address(forwarded))
        except ValueError:
            raise Forbidden("Invalid ingress identity.") from None
    return peer


def check_origin() -> None:
    expected = current_app.config["ADMIN_ORIGIN"]
    if not expected:
        raise AdminUnavailable("Admin origin is not configured.")
    origin = request.headers.get("Origin")
    mutation = request.method not in {"GET", "HEAD", "OPTIONS"}
    if (mutation and origin != expected) or (origin is not None and origin != expected):
        raise Forbidden("Same-origin request required.")
    if request.headers.get("Sec-Fetch-Site") not in {None, "same-origin", "none"}:
        raise Forbidden("Same-origin request required.")


def request_context() -> AuditContext:
    # Caller request IDs may be up to 128 chars; audits use an independent safe ID.
    correlation = hashlib.sha256(str(g.get("request_id", "")).encode()).hexdigest()
    principal = g.get("admin_principal")
    ip = trusted_ip()
    return AuditContext(
        correlation,
        principal.user_id if principal else None,
        principal.role if principal else None,
        principal.handle if principal else None,
        ip=None if ip == "unknown" else ip,
        user_agent=request.headers.get("User-Agent"),
    )


@dataclass(frozen=True, repr=False)
class Preauth:
    bearer: str
    csrf: str
    purpose: str = "preauth"
    challenge_hash: str | None = None


def preauth(bearer: str | None, *, stamp: datetime | None = None) -> Preauth | None:
    if not bearer or not sessions.TOKEN_PATTERN.fullmatch(bearer):
        return None
    entry = admin_store.state(
        "preauth", token_hash(bearer), sessions.milliseconds(stamp or sessions.now())
    )
    if entry is None:
        return None
    body = entry.payload
    if (
        set(body) != {"csrf", "purpose", "challenge_hash"}
        or not isinstance(body["csrf"], str)
        or not sessions.TOKEN_PATTERN.fullmatch(body["csrf"])
        or not isinstance(body["purpose"], str)
        or body["purpose"] not in {"preauth", "password", "invite", "bootstrap", "recovery"}
        or not 0 < entry.absolute - entry.seen <= 600000
        or entry.absolute != entry.expires
        or (
            body["challenge_hash"] is not None
            and (not isinstance(body["challenge_hash"], str) or len(body["challenge_hash"]) != 64)
        )
    ):
        raise AdminUnavailable("Pre-authentication state is unavailable.")
    return Preauth(bearer, body["csrf"], body["purpose"], body["challenge_hash"])


def create_preauth(*, purpose: str = "preauth", challenge_hash: str | None = None) -> Preauth:
    # Internal context rotation only; caller must atomically bind/consume SQL proofs.
    if purpose not in {"preauth", "password", "invite", "bootstrap", "recovery"}:
        raise ValueError("Invalid restricted purpose")
    stamp = sessions.milliseconds(sessions.now())
    result = Preauth(secrets.token_urlsafe(32), secrets.token_urlsafe(32), purpose, challenge_hash)
    admin_store.state(
        "preauth",
        token_hash(result.bearer),
        stamp,
        operation="put",
        payload={"csrf": result.csrf, "purpose": purpose, "challenge_hash": challenge_hash},
        absolute=stamp + 600000,
        idle=600000,
    )
    return result


def rotate_preauth(old: Preauth, *, purpose: str, challenge_hash: str) -> Preauth:
    # Delete before replacement so a partial failure yields no reused CSRF/authority.
    admin_store.state(
        "preauth", token_hash(old.bearer), sessions.milliseconds(sessions.now()), operation="delete"
    )
    return create_preauth(purpose=purpose, challenge_hash=challenge_hash)


def _restricted(context: Preauth, permission: str, stamp: datetime) -> int | None:
    if permission in {"auth.password", "auth.recover", "invite.accept"}:
        if context.purpose != "preauth" or context.challenge_hash is not None:
            raise Unauthorized()
        return None
    allowed = {"password"} if permission == "auth.complete" else {"invite", "bootstrap", "recovery"}
    if context.purpose not in allowed or context.challenge_hash is None:
        raise Unauthorized()
    if db.session().in_transaction():
        raise AdminUnavailable("Uncertain authentication transaction.")
    try:
        with db.session.begin():
            row = db.session.execute(
                select(AdminChallenge, AdminUser)
                .join(AdminUser, AdminUser.id == AdminChallenge.user_id)
                .where(AdminChallenge.token_hash == context.challenge_hash)
            ).one_or_none()
            if row is None:
                raise Unauthorized()
            challenge, user = row
            if (
                challenge.purpose != context.purpose
                or challenge.expires_at <= stamp
                or challenge.consumed_at is not None
                or challenge.attempts >= 5
                or challenge.generation != user.credential_generation
                or user.status == "disabled"
            ):
                raise Unauthorized()
            if context.purpose == "password" and (
                user.status != "active"
                or not user.password_hash
                or not user.totp_ciphertext
                or not user.totp_key_id
            ):
                raise Unauthorized()
            return int(user.id)
    except SQLAlchemyError:
        raise AdminUnavailable("Authentication authority is unavailable.") from None


def credential_limits(
    kind: str,
    identifier: str,
    *,
    ip: str,
    stamp: datetime | None = None,
    include_ip: bool = True,
) -> None:
    stamp = stamp or sessions.now()
    normalized = identifier[:254].strip().lower()
    signature = identity(normalized)
    scope = "login" if kind == "password" else "factor"
    buckets = [(f"{scope}:identity:{signature}", 5)]
    if include_ip:
        buckets.insert(0, (f"{scope}:ip:{identity(ip)}", 10))
    admin_store.take_limits(buckets, sessions.milliseconds(stamp))
    _, shadow_lock = admin_store.failure(signature, sessions.milliseconds(stamp))
    if db.session().in_transaction():
        raise AdminUnavailable("Uncertain authentication transaction.")
    try:
        with db.session.begin():
            locked = db.session.scalar(
                select(AdminUser.locked_until).where(AdminUser.email == normalized)
            )
    except SQLAlchemyError:
        raise AdminUnavailable("Authentication authority is unavailable.") from None
    deadline = max(shadow_lock, sessions.milliseconds(locked) if locked else 0)
    if deadline > sessions.milliseconds(stamp):
        raise AdminRateLimited(math.ceil((deadline - sessions.milliseconds(stamp)) / 1000))


def record_failure(
    identifier: str,
    context: AuditContext,
    *,
    action: str = "login.failure",
    stamp: datetime | None = None,
) -> None:
    if db.session().in_transaction():
        raise AdminUnavailable("Failure recording requires a clean owning session.")
    stamp = stamp or sessions.now()
    try:
        with db.session.begin():
            record_failure_in_transaction(identifier, context, action=action, stamp=stamp)
    except SQLAlchemyError:
        raise AdminUnavailable("Failure recording is unavailable.") from None


def record_failure_in_transaction(
    identifier: str,
    context: AuditContext,
    *,
    action: str = "login.failure",
    stamp: datetime | None = None,
) -> None:
    if not db.session().in_transaction() or action not in {
        "login.failure",
        "totp.rejected",
        "step_up.failure",
        "recovery.rejected",
    }:
        raise ValueError("Invalid failure transition")
    stamp = stamp or sessions.now()
    signature = identity(identifier)
    sessions.management_lock()
    # Redis may conservatively count a rolled-back attempt, never grant authority.
    admin_store.failure(signature, sessions.milliseconds(stamp), operation="fail")
    user = db.session.scalar(
        select(AdminUser)
        .where(AdminUser.email == identifier[:254].strip().lower())
        .with_for_update()
    )
    if user is not None:
        if user.locked_until is not None and user.locked_until <= stamp:
            user.failed_attempts, user.locked_until = 0, None
        if user.locked_until is None:
            user.failed_attempts += 1
            if user.failed_attempts >= 5:
                user.failed_attempts, user.locked_until = 5, stamp + timedelta(minutes=15)
                from app.services.notifications import register_intent

                event = record(
                    "account.locked", context, entity_id=user.id, after={"reason": "locked"}
                )
                owners = db.session.scalars(
                    select(AdminUser.id).where(
                        AdminUser.role == "owner",
                        AdminUser.status == "active",
                        AdminUser.password_hash.is_not(None),
                        AdminUser.totp_ciphertext.is_not(None),
                        AdminUser.totp_key_id.is_not(None),
                    )
                )
                for recipient in owners:
                    register_intent(event, recipient)
    protected = AuditContext(
        context.request_id,
        context.actor_id,
        context.actor_role,
        context.session_handle,
        signature,
        context.ip,
        context.user_agent,
    )
    record(
        action,
        protected,
        entity_id=user.id if user is not None else None,
        after={"reason": "invalid_proof", "outcome": "rejected"},
    )


def reset_failures_in_transaction(user_id: int) -> None:
    # Only the future complete password+TOTP login may call this, never password alone.
    if not db.session().in_transaction():
        raise ValueError("Reset requires an owning transaction")
    sessions.management_lock()
    user = db.session.scalar(select(AdminUser).where(AdminUser.id == user_id).with_for_update())
    if user is None:
        raise Unauthorized()
    user.failed_attempts, user.locked_until = 0, None
    admin_store.failure(
        identity(user.email), sessions.milliseconds(sessions.now()), operation="clear"
    )


def authorize_mutation_in_transaction(
    principal: sessions.Principal,
    permission: str,
) -> sessions.Principal:
    """Future sensitive writers recheck current permission under the shared lock."""
    if permission not in MUTATIONS - PREAUTH:
        raise Forbidden("Invalid mutation capability.")
    current = sessions.authorize_in_transaction(principal, step_up=permission in STEP_UP)
    if permission not in ROLE_PERMISSIONS.get(current.role, frozenset()):
        raise Forbidden()
    return current


def bootstrap_csrf() -> dict[str, Any]:
    if request.args:
        raise BadRequest("Bootstrap accepts no query parameters.")
    principal = g.get("admin_principal")
    if principal is not None:
        return {"data": {"csrf_token": principal.csrf}, "meta": {}}
    context = g.get("admin_preauth")
    if context is None:
        context = create_preauth()
        g.admin_new_preauth = context
    return {"data": {"csrf_token": context.csrf}, "meta": {}}


def _guard() -> Response | None:
    if not (request.path == PREFIX or request.path.startswith(PREFIX + "/")):
        return None
    # All namespaced errors, including unmatched/405, receive after-request policy.
    g.pop("admin_principal", None)
    g.pop("admin_preauth", None)
    g.pop("admin_logout_csrf", None)
    if request.url_rule is None:
        return None  # Preserve routing 404/405 before any origin/dependency access.
    check_origin()
    ip = trusted_ip()
    if request.method == "OPTIONS" and getattr(
        request.url_rule, "provide_automatic_options", False
    ):
        return current_app.make_default_options_response()
    try:
        permission = _policy(_view(current_app, request.url_rule, request.method), request.method)
    except RuntimeError:
        raise Forbidden("Unregistered admin capability.") from None
    stamp = sessions.now()
    if permission == "auth.bootstrap":
        admin_store.take_limits(
            [(f"bootstrap:ip:{identity(ip)}", 30)], sessions.milliseconds(stamp)
        )
    bearer = request.cookies.get(sessions.SESSION_COOKIE)
    if bearer:
        try:
            g.admin_principal = sessions.authenticate(bearer)
        except Unauthorized:
            if permission not in {"auth.bootstrap", "session.logout_self"}:
                raise
            if permission == "session.logout_self":
                stale = sessions.payload(bearer, stamp=stamp)
                if stale is not None:
                    g.admin_logout_csrf = stale.payload["csrf"]
    context = preauth(request.cookies.get(sessions.PREAUTH_COOKIE), stamp=stamp)
    g.admin_preauth = context
    principal = g.get("admin_principal")
    if permission == "auth.bootstrap":
        if request.args:
            raise BadRequest("Bootstrap accepts no query parameters.")
        if request.method == "HEAD" and principal is None and context is None:
            return current_app.response_class(status=200, mimetype="application/json")
        return None
    mutation = request.method not in {"GET", "HEAD", "OPTIONS"}
    if mutation:
        if request.args:
            raise BadRequest("Admin mutations accept JSON fields only.")
        request.max_content_length = 16384
        if request.content_length is not None and request.content_length > 16384:
            raise RequestEntityTooLarge()
        if request.mimetype != "application/json":
            raise UnsupportedMediaType()
        expected = (
            principal.csrf if principal else context.csrf if context else g.get("admin_logout_csrf")
        )
        supplied = request.headers.get("X-CSRF-Token", "")
        if (
            expected is None
            or sessions.TOKEN_PATTERN.fullmatch(supplied) is None
            or not hmac.compare_digest(expected, supplied)
        ):
            raise Forbidden("CSRF verification required.")
    if permission in PREAUTH:
        if principal is not None or context is None:
            raise Unauthorized()
        # Bound stale/consumed restricted proofs before SQL authority reads;
        # valid proofs also share the account quota after identity lookup.
        if permission in {"auth.complete", "auth.enrol"}:
            scope = "factor" if permission == "auth.complete" else "enrolment"
            admin_store.take_limits(
                [
                    (f"{scope}:ip:{identity(ip)}", 10),
                    (f"{scope}:context:{token_hash(context.bearer)}", 5),
                ],
                sessions.milliseconds(stamp),
            )
        user_id = _restricted(context, permission, stamp)
        body = request.get_json(silent=True)
        identifier = body.get("email", "") if isinstance(body, dict) else ""
        if not isinstance(identifier, str):
            identifier = ""
        if user_id is not None:
            try:
                with db.session.begin():
                    identifier = (
                        db.session.scalar(select(AdminUser.email).where(AdminUser.id == user_id))
                        or ""
                    )
            except SQLAlchemyError:
                raise AdminUnavailable("Authentication authority is unavailable.") from None
        if permission in {"auth.password", "auth.recover", "auth.complete"}:
            credential_limits(
                "password" if permission == "auth.password" else "factor",
                identifier,
                ip=ip,
                stamp=stamp,
                include_ip=permission != "auth.complete",
            )
        elif permission != "auth.enrol":
            admin_store.take_limits(
                [
                    (f"enrolment:ip:{identity(ip)}", 10),
                    (f"enrolment:context:{token_hash(context.bearer)}", 10),
                ],
                sessions.milliseconds(stamp),
            )
        return None
    if (
        permission == "session.logout_self"
        and principal is None
        and (context is not None or g.get("admin_logout_csrf"))
    ):
        return None
    if principal is None:
        raise Unauthorized()
    if permission not in ROLE_PERMISSIONS.get(principal.role, frozenset()):
        raise Forbidden()
    if permission in STEP_UP and not principal.has_step_up(sessions.now()):
        raise Forbidden("Fresh step-up authentication required.")
    if mutation:
        admin_store.take_limits(
            [(f"mutations:user:{principal.user_id}", 60)], sessions.milliseconds(stamp)
        )
    if permission == "account.step_up":
        try:
            with db.session.begin():
                email = (
                    db.session.scalar(
                        select(AdminUser.email).where(AdminUser.id == principal.user_id)
                    )
                    or ""
                )
        except SQLAlchemyError:
            raise AdminUnavailable("Authentication authority is unavailable.") from None
        credential_limits("factor", email, ip=ip, stamp=stamp)
    return None


def _headers(response: Response) -> Response:
    if request.path == PREFIX or request.path.startswith(PREFIX + "/"):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
        for header, _value in list(response.headers):
            if header.lower().startswith("access-control-"):
                response.headers.pop(header, None)
        for name in ("ETag", "Age", "Expires", "Last-Modified"):
            response.headers.pop(name, None)
        if g.pop("admin_clear_cookies", False) and response.status_code == 200:
            clear_session_cookie(response)
            response.delete_cookie(
                sessions.PREAUTH_COOKIE, secure=True, httponly=True, samesite="Strict", path="/"
            )
        installed = g.pop("admin_new_session", None)
        if installed is not None and response.status_code == 200:
            reservation, principal = installed
            session_cookie(response, reservation.bearer, principal.expires)
        context = g.pop("admin_new_preauth", None)
        if (
            context is not None
            and response.status_code == 200
            and request.method in {"GET", "POST"}
        ):
            response.set_cookie(
                sessions.PREAUTH_COOKIE,
                context.bearer,
                max_age=600,
                secure=True,
                httponly=True,
                samesite="Strict",
                path="/",
            )
    return response


def init_app(app: Flask) -> None:
    app.before_request(_guard)
    # Run after all other response hooks so public validators/CORS cannot escape.
    app.after_request_funcs.setdefault(None, []).insert(0, _headers)
