"""Transaction-owning admin account journeys; HTTP adapters never handle models.

Every writer takes management lock 801001 before row locks. SQL owns proof
consumption; Redis contexts can deny access but cannot recreate a consumed proof.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import wraps
from typing import Any, cast

from flask import current_app
from itsdangerous import BadData, URLSafeTimedSerializer
from sqlalchemy import func, select, update
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.exceptions import BadRequest

from app.core import admin_store
from app.core.credentials import CredentialBusy, hash_password, matching_counter, token_hash
from app.core.credentials import verify_password as check_password
from app.errors import AdminUnavailable, Conflict, Forbidden, ServiceUnavailable, Unauthorized
from app.extensions import db
from app.models.accounts import AdminChallenge, AdminInvite, AdminSession, AdminUser
from app.models.audit import AuditLog
from app.services import accounts, sessions
from app.services import admin_security as security
from app.services.audit import AuditContext, record
from app.services.notifications import (
    active_owner_ids as _owners,
)
from app.services.notifications import (
    cancel_private_invites,
    register_intent,
    register_private_invite,
)


@dataclass(frozen=True, repr=False)
class Transition:
    data: dict[str, Any]
    preauth: security.Preauth | None = None
    session: tuple[sessions.Reservation, sessions.Principal] | None = None
    clear: bool = False


def boundary[**P, R](function: Callable[P, R]) -> Callable[P, R]:
    @wraps(function)
    def wrapped(*args: P.args, **kwargs: P.kwargs) -> R:
        if db.session().in_transaction():
            raise Conflict("Account operation requires a clean owning session")
        try:
            return function(*args, **kwargs)
        except (SQLAlchemyError, CredentialBusy):
            raise AdminUnavailable("Account authority is unavailable.") from None
        except ServiceUnavailable:
            raise AdminUnavailable("Credential authority is unavailable.") from None

    return wrapped


def _hash(password: str) -> str:
    try:
        return hash_password(password)
    except ValueError as error:
        raise BadRequest(str(error)) from None


def _user(user_id: int) -> AdminUser:
    user = db.session.scalar(select(AdminUser).where(AdminUser.id == user_id).with_for_update())
    if user is None:
        raise Unauthorized()
    return cast(AdminUser, user)


def _actor(principal: sessions.Principal, permission: str) -> sessions.Principal:
    checked = sessions.authorize_in_transaction(principal, step_up=permission in security.STEP_UP)
    if permission not in security.ROLE_PERMISSIONS[checked.role]:
        raise Forbidden()
    return checked


def _cancel(user_id: int) -> None:
    db.session.execute(
        update(AdminChallenge)
        .where(AdminChallenge.user_id == user_id, AdminChallenge.consumed_at.is_(None))
        .values(consumed_at=sessions.now(), pending_totp_ciphertext=None, pending_totp_key_id=None)
    )


def _challenge(
    user: AdminUser, purpose: str, *, setup: bool = False, deadline: datetime | None = None
) -> tuple[str, str | None]:
    _cancel(user.id)
    token = secrets.token_urlsafe(32)
    row = AdminChallenge(
        user_id=user.id,
        token_hash=token_hash(token),
        purpose=purpose,
        generation=user.credential_generation,
        expires_at=min(
            deadline or datetime.max.replace(tzinfo=sessions.now().tzinfo),
            sessions.now() + timedelta(minutes=5 if purpose == "password" else 10),
        ),
    )
    secret = None
    if setup:
        raw = secrets.token_bytes(20)
        row.pending_totp_key_id, row.pending_totp_ciphertext = accounts._keyring().encrypt(
            user.id, raw
        )
        secret = base64.b32encode(raw).decode("ascii")
    db.session.add(row)
    db.session.flush()
    return token_hash(token), secret


def _proof(context: security.Preauth, purposes: set[str]) -> tuple[AdminChallenge, AdminUser]:
    sessions.management_lock()
    row = db.session.scalar(
        select(AdminChallenge)
        .where(AdminChallenge.token_hash == context.challenge_hash)
        .with_for_update()
    )
    if row is None:
        raise Unauthorized()
    user = _user(row.user_id)
    if (
        context.purpose not in purposes
        or row.purpose != context.purpose
        or row.consumed_at is not None
        or row.expires_at <= sessions.now()
        or row.attempts >= 5
        or row.generation != user.credential_generation
        or user.status == "disabled"
        or (user.locked_until is not None and user.locked_until > sessions.now())
    ):
        raise Unauthorized()
    return row, user


def _drop(context: security.Preauth) -> None:
    admin_store.state(
        "preauth",
        token_hash(context.bearer),
        sessions.milliseconds(sessions.now()),
        operation="delete",
    )


def _restricted(
    context: security.Preauth, purpose: str, digest: str, secret: str | None
) -> Transition:
    replacement = security.rotate_preauth(context, purpose=purpose, challenge_hash=digest)
    data: dict[str, Any] = {"csrf_token": replacement.csrf, "state": purpose}
    if secret is not None:
        data["secret"] = secret
        data["provisioning_uri"] = (
            "otpauth://totp/NaijaNews:Admin?secret=" + secret + "&issuer=NaijaNews"
        )
    return Transition(data, preauth=replacement)


def _alert(
    action: str,
    target: int,
    context: AuditContext,
    *,
    before: dict[str, object] | None = None,
    after: dict[str, object] | None = None,
    previous_owners: set[int] | None = None,
) -> AuditLog:
    event = record(action, context, entity_id=target, before=before, after=after)
    for recipient in (previous_owners or set()) | _owners():
        register_intent(event, recipient)
    return event


def _preserve_owner(user: AdminUser) -> None:
    if user.id in _owners() and len(_owners()) <= 1:
        raise Conflict("The last usable owner must remain active and enrolled.")


@boundary
def bootstrap(email: str, password: str, context: AuditContext) -> str:
    accounts._keyring()
    encoded = _hash(password)
    with db.session.begin():
        sessions.management_lock()
        if db.session.scalar(select(func.count()).select_from(AdminUser)):
            raise Conflict("Bootstrap is only available before the first account exists.")
        user = AdminUser(
            email=email.strip().lower(), role="owner", status="pending", password_hash=encoded
        )
        db.session.add(user)
        db.session.flush()
        token = secrets.token_urlsafe(32)
        db.session.add(
            AdminChallenge(
                user_id=user.id,
                token_hash=token_hash(token),
                purpose="bootstrap",
                generation=user.credential_generation,
                expires_at=sessions.now() + timedelta(minutes=10),
            )
        )
        record("account.bootstrapped", context, entity_id=user.id, after={"status": "pending"})
    return token


@boundary
def login(email: str, password: str, context: security.Preauth, audit: AuditContext) -> Transition:
    digest = None
    with db.session.begin():
        sessions.management_lock()
        user = db.session.scalar(
            select(AdminUser).where(AdminUser.email == email).with_for_update()
        )
        valid, rehash = check_password(user.password_hash if user else None, password)
        if (
            valid
            and sessions._usable(user)
            and user is not None
            and (user.locked_until is None or user.locked_until <= sessions.now())
        ):
            if rehash:
                user.password_hash = _hash(password)
            digest, _ = _challenge(user, "password")
            record("login.challenge_started", audit, entity_id=user.id)
        else:
            security.record_failure_in_transaction(email, audit)
    if digest is None:
        raise Unauthorized()
    return _restricted(context, "password", digest, None)


@boundary
def complete(code: str, context: security.Preauth, audit: AuditContext) -> Transition:
    reservation = None
    with db.session.begin():
        row, user = _proof(context, {"password"})
        if accounts.verify_totp_in_transaction(user.id, code, audit, now=sessions.now()):
            row.consumed_at = sessions.now()
            security.reset_failures_in_transaction(user.id)
            reservation = sessions.reserve_in_transaction(user.id, audit)
        else:
            row.attempts += 1
            security.record_failure_in_transaction(user.email, audit)
    if reservation is None:
        raise Unauthorized()
    _drop(context)
    principal = sessions.activate(reservation, audit, action="login.success")
    return Transition(identity_data(principal), session=(reservation, principal), clear=True)


@boundary
def start_enrolment(
    token: str, password: str, context: security.Preauth, audit: AuditContext
) -> Transition:
    digest = secret = purpose = None
    with db.session.begin():
        sessions.management_lock()
        row = db.session.scalar(
            select(AdminChallenge)
            .where(AdminChallenge.token_hash == token_hash(token))
            .with_for_update()
        )
        user = _user(row.user_id) if row else None
        valid, _ = check_password(user.password_hash if user else None, password)
        if (
            row is not None
            and user is not None
            and valid
            and user.status != "disabled"
            and row.purpose in {"bootstrap", "recovery"}
            and row.pending_totp_ciphertext is None
            and row.consumed_at is None
            and row.attempts < 5
            and row.expires_at > sessions.now()
            and row.generation == user.credential_generation
            and (user.locked_until is None or user.locked_until <= sessions.now())
        ):
            purpose = row.purpose
            digest, secret = _challenge(user, purpose, setup=True, deadline=row.expires_at)
            record("enrolment.started", audit, entity_id=user.id)
        else:
            if row is not None and row.consumed_at is None and row.attempts < 5:
                row.attempts += 1
            security.record_failure_in_transaction(user.email if user else "", audit)
    if digest is None or purpose is None:
        raise Unauthorized()
    return _restricted(context, purpose, digest, secret)


@boundary
def confirm_enrolment(code: str, context: security.Preauth, audit: AuditContext) -> Transition:
    codes = None
    with db.session.begin():
        row, user = _proof(context, {"invite", "bootstrap", "recovery"})
        if row.pending_totp_ciphertext is None or row.pending_totp_key_id is None:
            raise Unauthorized()
        try:
            secret = accounts._keyring().decrypt(
                user.id, row.pending_totp_key_id, row.pending_totp_ciphertext
            )
        except ValueError:
            raise AdminUnavailable("Encrypted credential is unavailable.") from None
        counter = matching_counter(secret, code, sessions.now().timestamp(), -1)
        if counter is None:
            row.attempts += 1
            security.record_failure_in_transaction(user.email, audit, action="totp.rejected")
        else:
            user.totp_key_id, user.totp_ciphertext = (
                row.pending_totp_key_id,
                row.pending_totp_ciphertext,
            )
            user.last_totp_counter, user.status = counter, "active"
            row.consumed_at = sessions.now()
            row.pending_totp_key_id = row.pending_totp_ciphertext = None
            sessions.invalidate_all_in_transaction(user.id, audit)
            codes = accounts.regenerate_recovery_codes_in_transaction(user.id, audit)
            if context.purpose == "recovery":
                _alert("factor.reset", user.id, audit, after={"status": "active"})
            else:
                record("factor.rotated", audit, entity_id=user.id, after={"status": "active"})
            _cancel(user.id)
    if codes is None:
        raise Unauthorized()
    _drop(context)
    return Transition({"recovery_codes": list(codes)}, clear=True)


def identity_data(principal: sessions.Principal) -> dict[str, Any]:
    return {
        "id": principal.user_id,
        "role": principal.role,
        "permissions": sorted(security.ROLE_PERMISSIONS[principal.role]),
        "csrf_token": principal.csrf,
        "step_up_expires_at": (principal.step_up_at + timedelta(minutes=5)).isoformat()
        if principal.step_up_at
        else None,
    }


@boundary
def me(principal: sessions.Principal) -> Transition:
    with db.session.begin():
        current = _actor(principal, "account.read_self")
        data = identity_data(current)
        data["email"] = _user(current.user_id).email
    return Transition(data)


@boundary
def step_up(principal: sessions.Principal, code: str, audit: AuditContext) -> Transition:
    success = False
    with db.session.begin():
        current = _actor(principal, "account.step_up")
        user = _user(current.user_id)
        if accounts.verify_totp_in_transaction(user.id, code, audit, now=sessions.now()):
            row = db.session.get(AdminSession, current.handle)
            if row is None:
                raise Unauthorized()
            row.step_up_at = sessions.now()
            expires = (row.step_up_at + timedelta(minutes=5)).isoformat()
            record("step_up.success", audit, entity_id=user.id)
            success = True
        else:
            security.record_failure_in_transaction(user.email, audit, action="step_up.failure")
    if not success:
        raise Unauthorized()
    return Transition({"step_up_expires_at": expires})


@boundary
def logout(bearer: str | None, context: security.Preauth | None, audit: AuditContext) -> Transition:
    sessions.logout(bearer, audit)
    if context is not None:
        with db.session.begin():
            sessions.management_lock()
            if context.challenge_hash:
                target = db.session.scalar(
                    update(AdminChallenge)
                    .where(
                        AdminChallenge.token_hash == context.challenge_hash,
                        AdminChallenge.consumed_at.is_(None),
                    )
                    .values(
                        consumed_at=sessions.now(),
                        pending_totp_ciphertext=None,
                        pending_totp_key_id=None,
                    )
                    .returning(AdminChallenge.user_id)
                )
                if target is not None:
                    record("auth.challenge_cancelled", audit, entity_id=target)
        _drop(context)
    return Transition({}, clear=True)


@boundary
def recover(
    email: str, password: str, code: str, context: security.Preauth, audit: AuditContext
) -> Transition:
    digest = secret = None
    with db.session.begin():
        sessions.management_lock()
        user = db.session.scalar(
            select(AdminUser).where(AdminUser.email == email).with_for_update()
        )
        valid, _ = check_password(user.password_hash if user else None, password)
        if (
            valid
            and user is not None
            and accounts.redeem_recovery_code_in_transaction(user.id, code, audit)
        ):
            sessions.invalidate_all_in_transaction(user.id, audit)
            digest, secret = _challenge(user, "recovery", setup=True)
        else:
            security.record_failure_in_transaction(email, audit, action="login.failure")
    if digest is None:
        raise Unauthorized()
    return _restricted(context, "recovery", digest, secret)


@boundary
def change_password(
    principal: sessions.Principal, current_password: str, password: str, audit: AuditContext
) -> Transition:
    encoded = _hash(password)
    accepted = False
    with db.session.begin():
        current = _actor(principal, "account.change_password")
        user = _user(current.user_id)
        valid, _ = check_password(user.password_hash, current_password)
        if valid:
            user.password_hash = encoded
            sessions.invalidate_all_in_transaction(user.id, audit)
            _cancel(user.id)
            record("password.changed", audit, entity_id=user.id)
            accepted = True
        else:
            security.record_failure_in_transaction(user.email, audit)
    if not accepted:
        raise Unauthorized()
    return Transition({}, clear=True)


@boundary
def regenerate_codes(principal: sessions.Principal, audit: AuditContext) -> Transition:
    with db.session.begin():
        current = _actor(principal, "account.recovery_codes")
        codes = accounts.regenerate_recovery_codes_in_transaction(current.user_id, audit)
    return Transition({"recovery_codes": list(codes)})


@boundary
def invite(principal: sessions.Principal, email: str, role: str, audit: AuditContext) -> Transition:
    token = secrets.token_urlsafe(32)
    with db.session.begin():
        current = _actor(principal, "admin.invite")
        user = db.session.scalar(
            select(AdminUser).where(AdminUser.email == email).with_for_update()
        )
        if user is not None and user.status != "pending":
            raise Conflict("An account already uses this identity.")
        if user is not None:
            sessions.invalidate_all_in_transaction(user.id, audit)
            _cancel(user.id)
        revoked_ids = list(
            db.session.scalars(
                update(AdminInvite)
                .where(
                    AdminInvite.email == email,
                    AdminInvite.consumed_at.is_(None),
                    AdminInvite.revoked_at.is_(None),
                )
                .values(revoked_at=sessions.now())
                .returning(AdminInvite.id)
            )
        )
        cancel_private_invites(revoked_ids)
        stamp = sessions.now()
        row = AdminInvite(
            email=email,
            role=role,
            token_hash=token_hash(token),
            created_by=current.user_id,
            created_at=stamp,
            expires_at=stamp + timedelta(hours=24),
        )
        db.session.add(row)
        db.session.flush()
        event = _alert("invite.created", row.id, audit)
        register_private_invite(event, row, token)
        data = {"id": row.id, "token": token, "expires_at": row.expires_at.isoformat()}
    return Transition(data)


@boundary
def accept_invite(
    token: str, password: str, context: security.Preauth, audit: AuditContext
) -> Transition:
    if not sessions.TOKEN_PATTERN.fullmatch(token):
        raise BadRequest("Invalid invitation proof.")
    encoded = _hash(password)
    with db.session.begin():
        sessions.management_lock()
        row = db.session.scalar(
            select(AdminInvite).where(AdminInvite.token_hash == token_hash(token)).with_for_update()
        )
        if (
            row is None
            or row.consumed_at is not None
            or row.revoked_at is not None
            or row.expires_at <= sessions.now()
        ):
            raise Unauthorized()
        user = db.session.scalar(
            select(AdminUser).where(AdminUser.email == row.email).with_for_update()
        )
        if user is not None and user.status != "pending":
            raise Conflict("Account state changed.")
        if user is None:
            user = AdminUser(email=row.email, role=row.role, status="pending")
            db.session.add(user)
            db.session.flush()
        else:
            sessions.invalidate_all_in_transaction(user.id, audit)
        user.role, user.password_hash = row.role, encoded
        row.consumed_at = sessions.now()
        cancel_private_invites([row.id])
        digest, secret = _challenge(user, "invite", setup=True, deadline=row.expires_at)
        record("invite.accepted", audit, entity_id=user.id, after={"status": "pending"})
    return _restricted(context, "invite", digest, secret)


@boundary
def revoke_invite(principal: sessions.Principal, invite_id: int, audit: AuditContext) -> Transition:
    with db.session.begin():
        _actor(principal, "admin.revoke_invite")
        row = db.session.get(AdminInvite, invite_id, with_for_update=True)
        if row is None:
            raise Forbidden()
        if row.consumed_at is not None:
            raise Conflict("The invitation has already been accepted.")
        if row.revoked_at is None:
            row.revoked_at = sessions.now()
            cancel_private_invites([row.id])
            record("invite.revoked", audit, entity_id=row.id)
    return Transition({})


def _reset(user: AdminUser, audit: AuditContext) -> str:
    _preserve_owner(user)
    old_owners = _owners()
    user.status = "pending"
    user.totp_key_id = user.totp_ciphertext = None
    user.last_totp_counter = -1
    sessions.invalidate_all_in_transaction(user.id, audit)
    _cancel(user.id)
    # Invalidate the entire old recovery set at reset, before new enrolment.
    user.recovery_generation += 1
    token = secrets.token_urlsafe(32)
    db.session.add(
        AdminChallenge(
            user_id=user.id,
            token_hash=token_hash(token),
            purpose="recovery",
            generation=user.credential_generation,
            expires_at=sessions.now() + timedelta(minutes=10),
        )
    )
    _alert("factor.reset", user.id, audit, previous_owners=old_owners, after={"status": "pending"})
    return token


@boundary
def manage(
    principal: sessions.Principal, user_id: int, changes: dict[str, Any], audit: AuditContext
) -> Transition:
    if len(changes) != 1 or not set(changes) <= {"role", "active", "reset_factor"}:
        raise BadRequest("Request exactly one supported account change.")
    data: dict[str, Any] = {}
    with db.session.begin():
        _actor(principal, "admin.manage")
        user = _user(user_id)
        old_owners = _owners()
        if "reset_factor" in changes:
            if changes["reset_factor"] is not True or user.status == "disabled":
                raise Conflict("Account cannot be reset in this state.")
            data["token"] = _reset(user, audit)
        else:
            old: dict[str, object] = {"role": user.role, "status": user.status}
            if "role" in changes:
                role = changes["role"]
                if role not in {"viewer", "editor", "owner"}:
                    raise BadRequest("Invalid role.")
                if role == user.role:
                    return Transition({})
                if role != "owner":
                    _preserve_owner(user)
                user.role = role
                action = "role.changed"
            else:
                active = changes["active"]
                if type(active) is not bool:
                    raise BadRequest("active must be boolean.")
                if (active and user.status == "active") or (
                    not active and user.status == "disabled"
                ):
                    return Transition({})
                if active and not (
                    user.password_hash and user.totp_ciphertext and user.totp_key_id
                ):
                    raise Conflict("Enrolment must be completed before activation.")
                if not active:
                    _preserve_owner(user)
                user.status = "active" if active else "disabled"
                action = "account.enabled" if active else "account.disabled"
            sessions.invalidate_all_in_transaction(user.id, audit)
            _cancel(user.id)
            if action == "role.changed":
                _alert(
                    action,
                    user.id,
                    audit,
                    before=old,
                    after={"role": user.role, "status": user.status},
                    previous_owners=old_owners,
                )
            else:
                record(action, audit, entity_id=user.id, before=old, after={"status": user.status})
    return Transition(data, clear=user_id == principal.user_id)


@boundary
def operator_reset(email: str, audit: AuditContext) -> str:
    with db.session.begin():
        sessions.management_lock()
        user = db.session.scalar(
            select(AdminUser).where(AdminUser.email == email).with_for_update()
        )
        if user is None or user.status == "disabled":
            raise Conflict("Account cannot be reset in this state.")
        return _reset(user, audit)


@boundary
def emergency_reset(email: str, secret: bytes, code: str, audit: AuditContext) -> None:
    """Operator proved the replacement offline; never leave a sole owner half-enrolled."""
    with db.session.begin():
        sessions.management_lock()
        counter = matching_counter(secret, code, sessions.now().timestamp(), -1)
        if counter is None:
            raise Unauthorized()
        user = db.session.scalar(
            select(AdminUser).where(AdminUser.email == email).with_for_update()
        )
        if user is None or user.status != "active" or user.role != "owner":
            raise Conflict("Emergency replacement requires an active owner.")
        user.totp_key_id, user.totp_ciphertext = accounts._keyring().encrypt(user.id, secret)
        user.last_totp_counter = counter
        sessions.invalidate_all_in_transaction(user.id, audit)
        _cancel(user.id)
        user.recovery_generation += 1
        _alert("factor.reset", user.id, audit, after={"status": "active"})
    # Recovery codes are regenerated only after ordinary password+new-TOTP login and step-up.


@boundary
def list_accounts(
    principal: sessions.Principal, *, invites: bool, limit: int, cursor: str | None
) -> dict[str, Any]:
    permission = "admin.list_invites" if invites else "admin.list"
    if not 1 <= limit <= 100:
        raise BadRequest("Invalid page limit.")
    signer = URLSafeTimedSerializer(
        current_app.config["SECRET_KEY"],
        salt="admin-lists-v1",
        signer_kwargs={"digest_method": hashlib.sha256},
    )
    after = 0
    if cursor:
        try:
            value = signer.loads(cursor, max_age=600)
            if (
                not isinstance(value, list)
                or len(value) != 4
                or value[:3] != [principal.user_id, principal.generation, permission]
                or type(value[3]) is not int
                or value[3] < 1
            ):
                raise BadData("Invalid binding")
            after = value[3]
        except BadData:
            raise BadRequest("Invalid account cursor.") from None
    with db.session.begin():
        _actor(principal, permission)
        if invites:
            rows = db.session.scalars(
                select(AdminInvite)
                .where(AdminInvite.id > after)
                .order_by(AdminInvite.id)
                .limit(limit + 1)
            ).all()
            result = [
                {
                    "id": row.id,
                    "email": row.email,
                    "role": row.role,
                    "expires_at": row.expires_at.isoformat(),
                    "consumed": row.consumed_at is not None,
                    "revoked": row.revoked_at is not None,
                }
                for row in rows[:limit]
            ]
        else:
            users = db.session.scalars(
                select(AdminUser)
                .where(AdminUser.id > after)
                .order_by(AdminUser.id)
                .limit(limit + 1)
            ).all()
            result = [
                {"id": user.id, "email": user.email, "role": user.role, "status": user.status}
                for user in users[:limit]
            ]
        more = len(rows if invites else users) > limit
        next_cursor = (
            signer.dumps([principal.user_id, principal.generation, permission, result[-1]["id"]])
            if more
            else None
        )
    return {"data": result, "meta": {"next_cursor": next_cursor}}
