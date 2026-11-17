"""Transactional notification intents. Provider delivery belongs to Stage 8a.8."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert

from app.errors import Conflict
from app.extensions import db
from app.models.audit import AuditLog
from app.models.notifications import NotificationIntent


def register_intent(event: AuditLog, recipient_id: int) -> None:
    """Register a redacted owner-alert intent; no secrets or email side effect."""
    if not db.session().in_transaction():
        raise Conflict("Notification intent requires an owning transaction")
    if event.action not in {"invite.created", "role.changed", "factor.reset", "account.locked"}:
        raise ValueError("Unsupported security alert")
    db.session.execute(
        insert(NotificationIntent)
        .values(
            id=str(uuid4()),
            event_id=event.id,
            recipient_id=recipient_id,
            payload={"action": event.action, "entity_id": event.entity_id},
        )
        .on_conflict_do_nothing(
            index_elements=[NotificationIntent.event_id, NotificationIntent.recipient_id]
        )
    )
    db.session.flush()


def claim_pending(*, limit: int = 20, now: datetime | None = None) -> list[tuple[str, str]]:
    """Polling is the recovery source of truth; no broker publication is needed.

    Each claim consumes one bounded attempt, including a crashed consumer.
    The lease token fences late workers. This does not contact a provider.
    """
    if db.session().in_transaction():
        raise Conflict("Notification claim requires a clean owning session")
    if not 1 <= limit <= 100:
        raise ValueError("Invalid claim limit")
    stamp = now or datetime.now(UTC)
    result = []
    with db.session.begin():
        rows = db.session.scalars(
            select(NotificationIntent)
            .where(
                NotificationIntent.state.in_(["pending", "leased"]),
                NotificationIntent.due_at <= stamp,
                or_(
                    NotificationIntent.lease_until.is_(None),
                    NotificationIntent.lease_until <= stamp,
                ),
            )
            .order_by(NotificationIntent.due_at, NotificationIntent.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        ).all()
        for row in rows:
            if row.attempts >= 5 or stamp >= row.created_at + timedelta(hours=24):
                row.state, row.lease_token, row.lease_until = "failed", None, None
                continue
            token = str(uuid4())
            row.state, row.lease_token = "leased", token
            row.lease_until = stamp + timedelta(seconds=60)
            row.attempts += 1
            result.append((row.id, token))
    return result


def finish_attempt(
    identifier: str, lease_token: str, *, sent: bool, now: datetime | None = None
) -> bool:
    if db.session().in_transaction():
        raise Conflict("Notification completion requires a clean owning session")
    stamp = now or datetime.now(UTC)
    with db.session.begin():
        row = db.session.scalar(
            select(NotificationIntent).where(NotificationIntent.id == identifier).with_for_update()
        )
        if (
            row is None
            or row.state != "leased"
            or row.lease_token != lease_token
            or row.lease_until is None
            or row.lease_until <= stamp
        ):
            return False
        row.lease_token, row.lease_until = None, None
        if sent:
            row.state, row.sent_at = "sent", stamp
        elif row.attempts >= 5 or stamp >= row.created_at + timedelta(hours=24):
            row.state = "failed"
        else:
            row.state = "pending"
            row.due_at = stamp + timedelta(seconds=min(3600, 5 * 2 ** (row.attempts - 1)))
    return True
