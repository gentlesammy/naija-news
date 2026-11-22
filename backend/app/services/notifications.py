"""Transactional security outbox. Workers deliver only fenced, committed intents."""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime, timedelta
from time import monotonic
from typing import cast
from uuid import uuid4

from flask import current_app, has_app_context
from marshmallow import ValidationError
from marshmallow.validate import Email
from sqlalchemy import event as sa_event
from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, SessionTransaction

from app.core.admin_country import CountryLookup, country_code, resolve_country
from app.core.admin_mail import MailProvider, SecurityMail
from app.core.credentials import Keyring, token_hash
from app.errors import Conflict
from app.extensions import db
from app.models.accounts import AdminInvite, AdminUser
from app.models.audit import AuditLog
from app.models.notifications import NotificationIntent
from app.services.audit import AuditContext, record

logger = logging.getLogger(__name__)
TASK_NAME = "admin_notifications.dispatch"
RESERVED_ACTIONS = frozenset({"publisher.disabled", "removal.executed"})
_SUBJECTS = {
    "invite.created": "An administrator was invited",
    "role.changed": "An administrator's role changed",
    "factor.reset": "An administrator's second factor was reset",
    "account.locked": "An administrator's account was temporarily locked",
    "login.country_changed": "An administrator signed in from a new country",
}
_WAKEUP = "admin_notification_wakeup"


def active_owner_ids() -> set[int]:
    return set(
        db.session.scalars(
            select(AdminUser.id).where(
                AdminUser.role == "owner",
                AdminUser.status == "active",
                func.length(AdminUser.password_hash) > 0,
                func.length(AdminUser.totp_ciphertext) > 0,
                func.length(AdminUser.totp_key_id) > 0,
            )
        )
    )


def _mark_wakeup() -> None:
    if current_app.config["ADMIN_NOTIFICATION_PROVIDER"] == "disabled":
        return
    session = db.session()
    txn = session.get_nested_transaction() or session.get_transaction()
    session.info.setdefault(_WAKEUP, set()).add(txn)


@sa_event.listens_for(Session, "after_commit")
def _notify_after_commit(session: Session) -> None:
    pending = session.info.get(_WAKEUP)
    txn = session.get_nested_transaction() or session.get_transaction()
    if not pending or txn not in pending or txn is None:
        return
    pending.discard(txn)
    if txn.parent is not None:
        pending.add(txn.parent)
    elif has_app_context():
        try:
            current_app.extensions["admin_notification_wakeup"]()
        except Exception:
            # The committed outbox is the recovery source. Never expose broker arguments.
            logger.warning("admin_notification_wakeup_failed")


@sa_event.listens_for(Session, "after_transaction_end")
def _forget_wakeup(session: Session, txn: SessionTransaction) -> None:
    if txn.parent is None:
        session.info.pop(_WAKEUP, None)
    elif pending := session.info.get(_WAKEUP):
        pending.discard(txn)


def register_intent(event: AuditLog, recipient_id: int) -> None:
    """Register a redacted owner-alert intent; no secrets or email side effect."""
    if not db.session().in_transaction():
        raise Conflict("Notification intent requires an owning transaction")
    if event.action not in _SUBJECTS:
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
    _mark_wakeup()


def register_private_invite(event: AuditLog, invite: AdminInvite, token: str) -> None:
    ring = current_app.extensions.get("admin_invite_delivery_keyring")
    if not isinstance(ring, Keyring):
        # Disabled and console installations use the guarded one-time response.
        return
    if (
        not db.session().in_transaction()
        or event.action != "invite.created"
        or event.entity_id != invite.id
    ):
        raise Conflict("Private delivery must belong to its invitation transaction")
    key_id, ciphertext = ring.encrypt(invite.id, token.encode("ascii"), purpose="invite-delivery")
    db.session.execute(
        insert(NotificationIntent)
        .values(
            id=str(uuid4()),
            event_id=event.id,
            invite_id=invite.id,
            invite_ciphertext=ciphertext,
            invite_key_id=key_id,
            payload={"action": "invite.private", "entity_id": invite.id},
        )
        .on_conflict_do_nothing(index_elements=[NotificationIntent.invite_id])
    )
    _mark_wakeup()


def cancel_private_invites(invite_ids: list[int]) -> None:
    if invite_ids:
        db.session.execute(
            update(NotificationIntent)
            .where(
                NotificationIntent.invite_id.in_(invite_ids),
                NotificationIntent.state.in_(["pending", "leased"]),
            )
            .values(
                state="skipped",
                lease_token=None,
                lease_until=None,
                invite_ciphertext=None,
                invite_key_id=None,
            )
        )


def record_login_country(user: AdminUser, context: AuditContext) -> None:
    """The caller holds the activating login's account lock and transaction."""
    lookup = cast(CountryLookup | None, current_app.extensions.get("admin_country_lookup"))
    country = resolve_country(context.ip, lookup)
    if country is None or country == user.last_country:
        return
    previous = country_code(user.last_country)
    user.last_country = country
    if previous is None:
        return
    event = record(
        "login.country_changed",
        context,
        entity_id=user.id,
        before={"country": previous},
        after={"country": country},
    )
    for recipient in active_owner_ids():
        register_intent(event, recipient)


def _terminal(row: NotificationIntent, state: str) -> None:
    row.state, row.lease_token, row.lease_until = state, None, None
    row.invite_ciphertext, row.invite_key_id = None, None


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
                _terminal(row, "failed")
                continue
            token = str(uuid4())
            row.state, row.lease_token = "leased", token
            row.lease_until = stamp + timedelta(seconds=60)
            row.attempts += 1
            result.append((row.id, token))
    return result


def finish_attempt(
    identifier: str,
    lease_token: str,
    *,
    sent: bool,
    skipped: bool = False,
    now: datetime | None = None,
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
            _terminal(row, "sent")
            row.sent_at = stamp
        elif skipped:
            _terminal(row, "skipped")
        elif row.attempts >= 5 or stamp >= row.created_at + timedelta(hours=24):
            _terminal(row, "failed")
        else:
            row.state = "pending"
            row.due_at = min(
                row.created_at + timedelta(hours=24),
                stamp + timedelta(seconds=5 * 2 ** (row.attempts - 1)),
            )
    return True


def _valid_address(value: str) -> bool:
    if not 3 <= len(value) <= 254 or not value.isascii():
        return False
    try:
        Email()(value)
    except ValidationError:
        return False
    return True


def _private_mail(row: NotificationIntent, audit: AuditLog, stamp: datetime) -> SecurityMail | None:
    invite = db.session.get(AdminInvite, row.invite_id)
    if (
        invite is None
        or audit.action != "invite.created"
        or audit.entity_id != invite.id
        or row.payload != {"action": "invite.private", "entity_id": invite.id}
        or invite.consumed_at is not None
        or invite.revoked_at is not None
        or invite.expires_at <= stamp
        or not _valid_address(invite.email)
    ):
        return None
    ring = current_app.extensions.get("admin_invite_delivery_keyring")
    if not isinstance(ring, Keyring):
        raise RuntimeError("Private invite keyring is unavailable")
    if row.invite_key_id is None or row.invite_ciphertext is None:
        return None
    token = ring.decrypt(
        invite.id, row.invite_key_id, row.invite_ciphertext, purpose="invite-delivery"
    ).decode("ascii")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token) or token_hash(token) != invite.token_hash:
        return None
    # The admin enrolment UI consumes this fragment in a later stage. It never
    # reaches browser request URLs, proxy logs or Referrer headers on navigation.
    url = f"{current_app.config['ADMIN_ORIGIN']}/admin/invite#token={token}"
    return SecurityMail(
        row.id,
        "invite.private",
        invite.email,
        "NaijaNews administrator invitation",
        f"Accept your one-use invitation before {invite.expires_at.isoformat()}:\n{url}\n",
    )


def _message(identifier: str, lease: str, stamp: datetime) -> SecurityMail | None:
    with db.session.begin():
        row = db.session.get(NotificationIntent, identifier)
        if (
            row is None
            or row.state != "leased"
            or row.lease_token != lease
            or row.lease_until is None
            or row.lease_until - stamp < timedelta(seconds=15)
            or stamp >= row.created_at + timedelta(hours=24)
        ):
            return None
        audit = db.session.get(AuditLog, row.event_id)
        if audit is None:
            return None
        if row.invite_id is not None:
            return _private_mail(row, audit, stamp)
        recipient = db.session.get(AdminUser, row.recipient_id)
        subject = _SUBJECTS.get(audit.action)
        if (
            recipient is None
            or subject is None
            or not _valid_address(recipient.email)
            or row.payload != {"action": audit.action, "entity_id": audit.entity_id}
        ):
            return None
        # Former owners who were active at the event may receive a security
        # notice. Disabled identities and unrelated pending identities are suppressed.
        own_reset = (
            audit.action == "factor.reset"
            and audit.entity_id == recipient.id
            and recipient.status == "pending"
            and recipient.password_hash
        )
        if recipient.status != "active" and not own_reset:
            return None
        detail = ""
        if audit.action == "login.country_changed":
            before, after = (
                country_code(audit.before.get("country")),
                country_code(audit.after.get("country")),
            )
            if before is None or after is None or before == after:
                return None
            detail = f"\nApproximate sign-in country changed from {before} to {after}."
            detail += "\nIP geolocation by DB-IP: https://db-ip.com"
        return SecurityMail(
            row.id,
            audit.action,
            recipient.email,
            f"NaijaNews security: {subject}",
            f"{subject}.{detail}\nEvent reference: {audit.id}\n",
        )


def dispatch_pending(*, provider: MailProvider | None = None, limit: int = 10) -> int:
    """Claim one at a time, release SQL before provider I/O, and fence completion."""
    if not 1 <= limit <= 20:
        raise ValueError("Invalid dispatch limit")
    transport = provider or cast(MailProvider | None, current_app.extensions.get("admin_mail"))
    if transport is None:
        return 0
    cutoff = monotonic() + 20
    delivered = 0
    for _ in range(limit):
        if monotonic() >= cutoff:
            break
        claims = claim_pending(limit=1)
        if not claims:
            break
        identifier, lease = claims[0]
        try:
            message = _message(identifier, lease, datetime.now(UTC))
            if message is not None:
                transport.send(message)
        except Exception:
            logger.warning("admin_notification_attempt_failed", extra={"delivery_id": identifier})
            finish_attempt(identifier, lease, sent=False)
        else:
            final = finish_attempt(
                identifier, lease, sent=message is not None, skipped=message is None
            )
            delivered += int(final and message is not None)
    return delivered
