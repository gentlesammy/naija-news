"""Bounded, allowlisted security audit records inside an owning transaction."""

from __future__ import annotations

import re
from dataclasses import dataclass
from ipaddress import ip_address
from uuid import UUID, uuid4

from sqlalchemy.dialects.postgresql import insert

from app.core.admin_country import country_code
from app.errors import Conflict
from app.extensions import db
from app.models.audit import AuditLog

ACTION_NAMES = frozenset(
    {
        "login.success",
        "login.challenge_started",
        "login.country_changed",
        "login.failure",
        "totp.accepted",
        "totp.rejected",
        "step_up.success",
        "step_up.failure",
        "account.locked",
        "session.revoked",
        "session.created",
        "session.rotated",
        "sessions.revoked",
        "password.changed",
        "factor.reset",
        "role.changed",
        "account.disabled",
        "account.enabled",
        "account.bootstrapped",
        "invite.created",
        "invite.revoked",
        "invite.accepted",
        "recovery.regenerated",
        "recovery.accepted",
        "recovery.rejected",
        "factor.rotated",
        "enrolment.started",
        "auth.challenge_cancelled",
    }
)
_FIELDS = frozenset(
    {
        "role",
        "status",
        "credential_generation",
        "recovery_generation",
        "reason",
        "outcome",
        "country",
    }
)
_LABELS = frozenset(
    {
        "viewer",
        "editor",
        "owner",
        "pending",
        "active",
        "disabled",
        "accepted",
        "rejected",
        "invalid_proof",
        "locked",
        "revoked",
    }
)


@dataclass(frozen=True)
class AuditContext:
    request_id: str
    actor_id: int | None = None
    actor_role: str | None = None
    session_handle: str | None = None
    principal_hash: str | None = None
    ip: str | None = None
    user_agent: str | None = None


def _state(values: dict[str, object] | None) -> dict[str, object]:
    result = dict(values or {})
    for name, value in result.items():
        if name not in _FIELDS or not (
            (name.endswith("generation") and type(value) is int and value >= 0)
            or (name == "country" and country_code(value) is not None)
            or (
                name not in {"credential_generation", "recovery_generation", "country"}
                and isinstance(value, str)
                and value in _LABELS
            )
        ):
            raise ValueError("Audit state contains unsupported fields or values")
    return result


def record(
    action: str,
    context: AuditContext,
    *,
    entity_id: int | None = None,
    before: dict[str, object] | None = None,
    after: dict[str, object] | None = None,
    event_id: str | None = None,
) -> AuditLog:
    """Never commit; retries of the same event ID must have identical content."""
    if not db.session().in_transaction():
        raise Conflict("Audit requires an owning transaction")
    if action not in ACTION_NAMES or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", context.request_id):
        raise ValueError("Invalid audit event metadata")
    if context.actor_role not in {None, "viewer", "editor", "owner"}:
        raise ValueError("Invalid actor role")
    if context.actor_id is not None and context.actor_id < 1:
        raise ValueError("Invalid actor ID")
    if context.session_handle is not None:
        UUID(context.session_handle)
    if context.principal_hash is not None and not re.fullmatch(
        r"[0-9a-f]{64}", context.principal_hash
    ):
        raise ValueError("Invalid principal correlation")
    if context.user_agent is not None:
        # User agents can contain attacker-supplied bearer material. Store only a
        # one-way correlation, never the raw text, within the bounded column.
        import hashlib

        agent = "sha256:" + hashlib.sha256(context.user_agent[:4096].encode()).hexdigest()
    else:
        agent = None
    identifier = str(UUID(event_id)) if event_id else str(uuid4())
    values = {
        "id": identifier,
        "actor_id": context.actor_id,
        "actor_role": context.actor_role,
        "action": action,
        "entity_id": entity_id,
        "before": _state(before),
        "after": _state(after),
        "request_id": context.request_id,
        "session_handle": context.session_handle,
        "principal_hash": context.principal_hash,
        "ip": str(ip_address(context.ip)) if context.ip else None,
        "user_agent": agent,
    }
    db.session.execute(
        insert(AuditLog).values(**values).on_conflict_do_nothing(index_elements=[AuditLog.id])
    )
    row = db.session.get(AuditLog, identifier, populate_existing=True)
    if row is None or any(getattr(row, key) != value for key, value in values.items()):
        raise Conflict("Audit event identity already represents another operation")
    db.session.flush()
    return row
