"""Mutable delivery state is separate from immutable audit."""

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db


# Flask-SQLAlchemy dynamically defines db.Model, as in the existing model modules.
class NotificationIntent(db.Model):  # type: ignore[name-defined]
    __tablename__ = "notification_intents"
    __table_args__ = (
        UniqueConstraint("event_id", "recipient_id"),
        UniqueConstraint("invite_id"),
        Index(
            "ix_notification_intents_recovery_due",
            "due_at",
            "id",
            postgresql_where=text("state IN ('pending','leased')"),
        ),
        CheckConstraint(
            "state IN ('pending','leased','sent','failed','skipped')", name="intent_state"
        ),
        CheckConstraint("attempts BETWEEN 0 AND 5", name="intent_attempts"),
        CheckConstraint("(recipient_id IS NULL) <> (invite_id IS NULL)", name="intent_destination"),
        CheckConstraint(
            "(invite_ciphertext IS NULL) = (invite_key_id IS NULL) AND "
            "(invite_ciphertext IS NULL OR "
            "(invite_id IS NOT NULL AND state IN ('pending','leased'))) AND "
            "(invite_id IS NULL OR state NOT IN ('pending','leased') "
            "OR invite_ciphertext IS NOT NULL)",
            name="intent_invite_secret",
        ),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    event_id: Mapped[str] = mapped_column(ForeignKey("audit_log.id", ondelete="RESTRICT"))
    recipient_id: Mapped[int | None] = mapped_column(
        ForeignKey("admin_users.id", ondelete="RESTRICT")
    )
    invite_id: Mapped[int | None] = mapped_column(
        ForeignKey("admin_invites.id", ondelete="RESTRICT")
    )
    invite_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary)
    invite_key_id: Mapped[str | None] = mapped_column(String(64))
    payload: Mapped[dict[str, object]] = mapped_column(JSONB)
    state: Mapped[str] = mapped_column(String(16), default="pending", server_default="pending")
    attempts: Mapped[int] = mapped_column(default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    due_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_token: Mapped[str | None] = mapped_column(String(36))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
