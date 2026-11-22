"""Durable session authority with bounded Redis payloads and audited revocation.

Internal issuance accepts ONLY an already proved identity. HTTP login/proof
consumption is Stage 8a.6; no route exposes these issuance primitives directly.
"""

from __future__ import annotations

import re
import secrets
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from ipaddress import ip_address
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select, text, update
from sqlalchemy.exc import SQLAlchemyError

from app.core import admin_store
from app.core.credentials import token_hash
from app.errors import AdminUnavailable, Conflict, Forbidden, Unauthorized
from app.extensions import db
from app.models.accounts import AdminSession, AdminUser
from app.services.accounts import ADMIN_MANAGEMENT_LOCK
from app.services.audit import AuditContext, record

SESSION_COOKIE = "__Host-session"
PREAUTH_COOKIE = "__Host-admin-preauth"
TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}\Z")
IDLE = 1800000
ABSOLUTE = 28800000
MAX_SESSIONS = 20


def now() -> datetime:
    return datetime.now(UTC)


def milliseconds(stamp: datetime) -> int:
    if stamp.tzinfo is None:
        raise ValueError("UTC-aware server time required")
    return int(stamp.timestamp() * 1000)


def _clean() -> None:
    if db.session().in_transaction():
        raise Conflict("Session operation requires a clean owning session")


def management_lock() -> None:
    db.session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": ADMIN_MANAGEMENT_LOCK})


def _usable(user: AdminUser | None) -> bool:
    return bool(
        user is not None
        and user.status == "active"
        and user.password_hash
        and user.totp_ciphertext
        and user.totp_key_id
    )


@dataclass(frozen=True, repr=False)
class Reservation:
    handle: str
    user_id: int
    generation: int
    bearer: str
    csrf: str
    created: datetime
    ip: str | None
    device: str
    replaced_handle: str | None = None


@dataclass(frozen=True)
class Principal:
    handle: str
    user_id: int
    role: str
    generation: int
    expires: datetime
    step_up_at: datetime | None
    csrf: str = field(repr=False)
    bearer_hash: str = field(repr=False)

    def has_step_up(self, stamp: datetime) -> bool:
        return self.step_up_at is not None and timedelta(0) <= stamp - self.step_up_at < timedelta(
            minutes=5
        )


def reserve_in_transaction(
    user_id: int,
    context: AuditContext,
    *,
    stamp: datetime | None = None,
    replaced_handle: str | None = None,
) -> Reservation:
    """Compose after proof consumption, taking management lock BEFORE account locks."""
    if not db.session().in_transaction():
        raise Conflict("Session reservation requires an owning transaction")
    management_lock()
    user = db.session.scalar(select(AdminUser).where(AdminUser.id == user_id).with_for_update())
    stamp = stamp or now()
    if (
        not _usable(user)
        or user is None
        or (user.locked_until is not None and user.locked_until > stamp)
    ):
        raise Unauthorized()
    count = (
        db.session.scalar(
            select(func.count())
            .select_from(AdminSession)
            .where(
                AdminSession.user_id == user_id,
                AdminSession.state.in_(["pending", "active"]),
                AdminSession.expires_at > stamp,
            )
        )
        or 0
    )
    if count >= MAX_SESSIONS:
        raise AdminUnavailable("Session capacity exceeded; revoke an existing session.")
    reservation = Reservation(
        str(uuid4()),
        user_id,
        user.credential_generation,
        secrets.token_urlsafe(32),
        secrets.token_urlsafe(32),
        stamp,
        str(ip_address(context.ip)) if context.ip else None,
        _device(context.user_agent),
        replaced_handle,
    )
    db.session.add(
        AdminSession(
            id=reservation.handle,
            user_id=user_id,
            bearer_hash=token_hash(reservation.bearer),
            generation=user.credential_generation,
            state="pending",
            created_at=stamp,
            expires_at=stamp + timedelta(minutes=5),
        )
    )
    db.session.flush()
    return reservation


def _device(agent: str | None) -> str:
    # Do not retain attacker-controlled raw user agents or embedded secrets.
    for name in ("Firefox", "Edg", "Chrome", "Safari"):
        if name in (agent or "")[:4096]:
            return "Edge" if name == "Edg" else name
    return "Other"


def _payload(reservation: Reservation) -> dict[str, Any]:
    return {
        "handle": reservation.handle,
        "user_id": reservation.user_id,
        "generation": reservation.generation,
        "csrf": reservation.csrf,
        "created": milliseconds(reservation.created),
        "ip": reservation.ip,
        "device": reservation.device,
    }


def _validate(entry: admin_store.Entry) -> dict[str, Any]:
    body = entry.payload
    try:
        UUID(body["handle"])
        if (
            set(body) != {"handle", "user_id", "generation", "csrf", "created", "ip", "device"}
            or type(body["user_id"]) is not int
            or body["user_id"] < 1
            or type(body["generation"]) is not int
            or body["generation"] < 1
            or not isinstance(body["csrf"], str)
            or TOKEN_PATTERN.fullmatch(body["csrf"]) is None
            or type(body["created"]) is not int
            or entry.absolute != body["created"] + ABSOLUTE
            or not body["created"] <= entry.seen < entry.expires <= entry.absolute
            or entry.expires > entry.seen + IDLE
            or body["device"] not in {"Firefox", "Edge", "Chrome", "Safari", "Other"}
        ):
            raise ValueError("Invalid payload")
        if body["ip"] is not None:
            ip_address(body["ip"])
        return body
    except (ValueError, KeyError, TypeError, AttributeError):
        raise AdminUnavailable("Session state is unavailable.") from None


def payload(
    bearer: str | None, *, touch: bool = False, stamp: datetime | None = None
) -> admin_store.Entry | None:
    if not isinstance(bearer, str) or TOKEN_PATTERN.fullmatch(bearer) is None:
        return None
    entry = admin_store.state(
        "sessions",
        token_hash(bearer),
        milliseconds(stamp or now()),
        operation="touch" if touch else "read",
    )
    if entry is not None:
        _validate(entry)
    return entry


def _registry(
    body: dict[str, Any], bearer_hash: str, stamp: datetime, *, lock: bool = False
) -> tuple[AdminUser, AdminSession]:
    query = (
        select(AdminUser, AdminSession)
        .join(AdminSession, AdminSession.user_id == AdminUser.id)
        .where(
            AdminUser.id == body["user_id"],
            AdminSession.id == body["handle"],
            AdminSession.bearer_hash == bearer_hash,
        )
    )
    if lock:
        query = query.with_for_update()
    result = db.session.execute(query.execution_options(populate_existing=True)).one_or_none()
    if result is None:
        raise Unauthorized()
    user, row = result
    if (
        not _usable(user)
        or row.state != "active"
        or row.revoked_at is not None
        or row.expires_at <= stamp
        or row.generation != user.credential_generation
        or row.generation != body["generation"]
        or milliseconds(row.created_at) != body["created"]
        or row.expires_at != row.created_at + timedelta(hours=8)
    ):
        raise Unauthorized()
    return user, row


def authenticate(bearer: str | None, *, stamp: datetime | None = None) -> Principal:
    _clean()
    live_clock = stamp is None
    stamp = stamp or now()
    entry = payload(bearer, stamp=stamp)
    if entry is None or bearer is None:
        raise Unauthorized()
    digest = token_hash(bearer)
    try:
        with db.session.begin():
            user, row = _registry(entry.payload, digest, stamp)
            principal = Principal(
                row.id,
                user.id,
                user.role,
                row.generation,
                row.expires_at,
                row.step_up_at,
                entry.payload["csrf"],
                digest,
            )
    except SQLAlchemyError:
        raise AdminUnavailable("Session authority is unavailable.") from None
    if live_clock:
        stamp = now()
    if principal.expires <= stamp:
        raise Unauthorized()
    # Atomic existing-only touch: logout/deletion cannot be undone by a reader.
    touched = payload(bearer, touch=True, stamp=stamp)
    if live_clock:
        stamp = now()
    if (
        touched is None
        or touched.payload != entry.payload
        or principal.expires <= stamp
        or touched.expires <= milliseconds(stamp)
    ):
        raise Unauthorized()
    return principal


def authorize_in_transaction(
    principal: Principal, *, step_up: bool = False, stamp: datetime | None = None
) -> Principal:
    """Sensitive writes must call this before mutation, under the shared lock order."""
    if not db.session().in_transaction():
        raise Conflict("Sensitive authorization requires an owning transaction")
    live_clock = stamp is None
    management_lock()
    stamp = stamp or now()
    entry = admin_store.state("sessions", principal.bearer_hash, milliseconds(stamp))
    if entry is None:
        raise Unauthorized()
    body = _validate(entry)
    user, row = _registry(body, principal.bearer_hash, stamp, lock=True)
    if live_clock:
        stamp = now()
    checked = admin_store.state("sessions", principal.bearer_hash, milliseconds(stamp))
    if live_clock:
        stamp = now()
    if (
        checked is None
        or checked.payload != body
        or row.expires_at <= stamp
        or checked.expires <= milliseconds(stamp)
    ):
        raise Unauthorized()
    if user.id != principal.user_id or row.id != principal.handle:
        raise Unauthorized()
    current = Principal(
        row.id,
        user.id,
        user.role,
        row.generation,
        row.expires_at,
        row.step_up_at,
        body["csrf"],
        principal.bearer_hash,
    )
    if step_up and not current.has_step_up(stamp):
        raise Forbidden("Fresh step-up authentication required.")
    return current


def activate(
    reservation: Reservation,
    context: AuditContext,
    *,
    action: str = "session.created",
    stamp: datetime | None = None,
) -> Principal:
    """Pending SQL -> Redis NX -> active SQL + audit -> caller may set cookie."""
    _clean()
    live_clock = stamp is None
    stamp = stamp or now()
    digest = token_hash(reservation.bearer)
    admin_store.state(
        "sessions",
        digest,
        milliseconds(stamp),
        operation="put",
        payload=_payload(reservation),
        absolute=milliseconds(reservation.created) + ABSOLUTE,
        idle=IDLE,
    )
    old_digest = None
    if action not in {"session.created", "login.success", "session.rotated"}:
        raise ValueError("Unsupported session transition")
    try:
        with db.session.begin():
            management_lock()
            user = db.session.scalar(
                select(AdminUser).where(AdminUser.id == reservation.user_id).with_for_update()
            )
            row = db.session.get(AdminSession, reservation.handle, with_for_update=True)
            if live_clock:
                stamp = now()
            if (
                not _usable(user)
                or user is None
                or (user.locked_until is not None and user.locked_until > stamp)
                or row is None
                or row.state != "pending"
                or row.expires_at <= stamp
                or row.generation != user.credential_generation
                or row.generation != reservation.generation
                or row.bearer_hash != digest
            ):
                raise Unauthorized()
            entry = payload(reservation.bearer, stamp=stamp)
            if live_clock:
                stamp = now()
            if row.expires_at <= stamp:
                raise Unauthorized()
            if (
                entry is None
                or entry.payload != _payload(reservation)
                or entry.expires <= milliseconds(stamp)
            ):
                raise AdminUnavailable("Session installation is unavailable.")
            if reservation.replaced_handle is not None:
                old = db.session.get(
                    AdminSession, reservation.replaced_handle, with_for_update=True
                )
                if (
                    old is None
                    or old.user_id != user.id
                    or old.state != "active"
                    or old.expires_at <= stamp
                ):
                    raise Unauthorized()
                old.state, old.revoked_at = "revoked", stamp
                old_digest = old.bearer_hash
            row.state, row.expires_at = "active", reservation.created + timedelta(hours=8)
            row.step_up_at = None
            event_context = AuditContext(
                context.request_id,
                user.id,
                user.role,
                row.id,
                ip=context.ip,
                user_agent=context.user_agent,
            )
            record(
                action,
                event_context,
                entity_id=user.id,
                after={"credential_generation": user.credential_generation},
            )
            if action == "login.success":
                from app.services.notifications import record_login_country

                record_login_country(user, event_context)
            principal = Principal(
                row.id,
                user.id,
                user.role,
                row.generation,
                row.expires_at,
                None,
                reservation.csrf,
                digest,
            )
    except SQLAlchemyError:
        _best_effort_delete(digest, stamp)
        raise AdminUnavailable("Session activation is unavailable.") from None
    except Exception:
        _best_effort_delete(digest, stamp)
        raise
    if old_digest:
        _best_effort_delete(old_digest, stamp)
    return principal


def issue(
    user_id: int, context: AuditContext, *, stamp: datetime | None = None
) -> tuple[Reservation, Principal]:
    """Internal proved-identity helper for consumers/tests, never a password endpoint."""
    _clean()
    try:
        with db.session.begin():
            reservation = reserve_in_transaction(user_id, context, stamp=stamp)
        return reservation, activate(reservation, context, stamp=stamp)
    except SQLAlchemyError:
        raise AdminUnavailable("Session authority is unavailable.") from None


def rotate(principal: Principal, context: AuditContext) -> tuple[Reservation, Principal]:
    _clean()
    try:
        with db.session.begin():
            current = authorize_in_transaction(principal)
            reservation = reserve_in_transaction(
                current.user_id, context, replaced_handle=current.handle
            )
        return reservation, activate(reservation, context, action="session.rotated")
    except SQLAlchemyError:
        raise AdminUnavailable("Session authority is unavailable.") from None


def _best_effort_delete(digest: str, stamp: datetime) -> None:
    # Durable SQL invalidation is authoritative; never log tokens on cleanup failure.
    with suppress(AdminUnavailable):
        admin_store.state("sessions", digest, milliseconds(stamp), operation="delete")


def revoke(
    principal: Principal, handle: str, context: AuditContext, *, target_id: int | None = None
) -> None:
    _clean()
    try:
        UUID(handle)
    except ValueError:
        raise Forbidden() from None
    stamp = now()
    digest = None
    try:
        with db.session.begin():
            current = authorize_in_transaction(principal, step_up=target_id is not None)
            target = target_id or current.user_id
            if target_id is not None and current.role != "owner":
                raise Forbidden()
            row = db.session.get(AdminSession, handle, with_for_update=True)
            if row is None or row.user_id != target:
                raise Forbidden()
            digest = row.bearer_hash
            if row.state != "revoked":
                row.state, row.revoked_at, row.step_up_at = "revoked", stamp, None
                record("session.revoked", context, entity_id=target, after={"outcome": "revoked"})
    except SQLAlchemyError:
        raise AdminUnavailable("Session revocation is unavailable.") from None
    if digest:
        _best_effort_delete(digest, stamp)


def invalidate_all_in_transaction(user_id: int, context: AuditContext) -> None:
    """Use for credential/role/factor changes; also revokes the acting session."""
    if not db.session().in_transaction():
        raise Conflict("Session invalidation requires an owning transaction")
    management_lock()
    user = db.session.scalar(select(AdminUser).where(AdminUser.id == user_id).with_for_update())
    if user is None:
        raise Unauthorized()
    user.credential_generation += 1
    db.session.execute(
        update(AdminSession)
        .where(AdminSession.user_id == user_id, AdminSession.state.in_(["pending", "active"]))
        .values(state="revoked", revoked_at=now(), step_up_at=None)
    )
    record(
        "sessions.revoked",
        context,
        entity_id=user_id,
        after={"credential_generation": user.credential_generation},
    )


def logout(bearer: str | None, context: AuditContext) -> None:
    """CSRF-checked own-context logout; revoked/expired handles are idempotent.

    The future HTTP adapter must check Origin/CSRF BEFORE this helper and clear
    cookies only after return. SQL failure never reports successful logout.
    """
    _clean()
    if not bearer or TOKEN_PATTERN.fullmatch(bearer) is None:
        return
    stamp = now()
    digest = token_hash(bearer)
    try:
        with db.session.begin():
            management_lock()
            row = db.session.scalar(
                select(AdminSession).where(AdminSession.bearer_hash == digest).with_for_update()
            )
            if row is not None and row.state != "revoked":
                row.state, row.revoked_at, row.step_up_at = "revoked", stamp, None
                record(
                    "session.revoked", context, entity_id=row.user_id, after={"outcome": "revoked"}
                )
    except SQLAlchemyError:
        raise AdminUnavailable("Logout authority is unavailable.") from None
    _best_effort_delete(digest, stamp)


def list_sessions(principal: Principal, *, target_id: int | None = None) -> dict[str, Any]:
    _clean()
    stamp = now()
    result = []
    try:
        with db.session.begin():
            current = authorize_in_transaction(principal, step_up=target_id is not None)
            target = target_id or current.user_id
            if target_id is not None and current.role != "owner":
                raise Forbidden()
            rows = db.session.scalars(
                select(AdminSession)
                .where(
                    AdminSession.user_id == target,
                    AdminSession.state == "active",
                    AdminSession.expires_at > stamp,
                )
                .order_by(AdminSession.created_at.desc(), AdminSession.id)
                .limit(MAX_SESSIONS)
            ).all()
            for row in rows:
                entry = admin_store.state("sessions", row.bearer_hash, milliseconds(stamp))
                if entry is None:
                    continue
                body = _validate(entry)
                if body["handle"] != row.id or body["generation"] != row.generation:
                    raise AdminUnavailable("Session state is unavailable.")
                result.append(
                    {
                        "id": row.id,
                        "current": row.id == current.handle,
                        "device": body["device"],
                        "ip": body["ip"],
                        "created_at": row.created_at.isoformat(),
                        "last_seen": datetime.fromtimestamp(entry.seen / 1000, UTC).isoformat(),
                    }
                )
    except SQLAlchemyError:
        raise AdminUnavailable("Session listing is unavailable.") from None
    return {"data": result, "meta": {"next_cursor": None}}
