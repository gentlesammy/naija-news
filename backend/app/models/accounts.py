"""Persistent admin identity; no authentication or transaction logic."""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    LargeBinary,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db
from app.models.base import TimestampMixin


# Flask-SQLAlchemy dynamically defines db.Model, as in the existing model modules.
class AdminUser(TimestampMixin, db.Model):  # type: ignore[name-defined]
    __tablename__ = "admin_users"
    __table_args__ = (
        CheckConstraint("role IN ('viewer','editor','owner')", name="admin_role"),
        CheckConstraint("status IN ('pending','active','disabled')", name="admin_status"),
        CheckConstraint(
            "email = lower(btrim(email)) AND length(email) BETWEEN 3 AND 254", name="admin_email"
        ),
        CheckConstraint(
            "credential_generation >= 1 AND recovery_generation >= 0 AND failed_attempts >= 0",
            name="admin_generations",
        ),
        CheckConstraint(
            "(totp_ciphertext IS NULL) = (totp_key_id IS NULL)", name="admin_factor_pair"
        ),
        CheckConstraint(
            "status <> 'active' OR (password_hash IS NOT NULL AND totp_ciphertext IS NOT NULL)",
            name="admin_active_factor",
        ),
        CheckConstraint("last_totp_counter >= -1", name="admin_counter"),
    )
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    role: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default="pending", server_default="pending")
    password_hash: Mapped[str | None] = mapped_column(String(255))
    credential_generation: Mapped[int] = mapped_column(BigInteger, default=1, server_default="1")
    recovery_generation: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    totp_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary)
    totp_key_id: Mapped[str | None] = mapped_column(String(64))
    last_totp_counter: Mapped[int] = mapped_column(BigInteger, default=-1, server_default="-1")
    failed_attempts: Mapped[int] = mapped_column(default=0, server_default="0")
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_country: Mapped[str | None] = mapped_column(String(2))


class AdminInvite(TimestampMixin, db.Model):  # type: ignore[name-defined]
    __tablename__ = "admin_invites"
    __table_args__ = (
        CheckConstraint("role IN ('viewer','editor','owner')", name="invite_role"),
        CheckConstraint("token_hash ~ '^[0-9a-f]{64}$'", name="invite_hash"),
        CheckConstraint(
            "email = lower(btrim(email)) AND length(email) BETWEEN 3 AND 254", name="invite_email"
        ),
        CheckConstraint("expires_at > created_at", name="invite_expiry"),
    )
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    email: Mapped[str] = mapped_column(String(254))
    role: Mapped[str] = mapped_column(String(16))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("admin_users.id", ondelete="RESTRICT"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AdminRecoveryCode(db.Model):  # type: ignore[name-defined]
    __tablename__ = "admin_recovery_codes"
    __table_args__ = (
        CheckConstraint("code_hash ~ '^[0-9a-f]{64}$'", name="recovery_hash"),
        CheckConstraint("generation >= 1", name="recovery_generation"),
    )
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("admin_users.id", ondelete="RESTRICT"), index=True
    )
    code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    generation: Mapped[int] = mapped_column(BigInteger)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AdminSession(db.Model):  # type: ignore[name-defined]
    __tablename__ = "admin_sessions"
    __table_args__ = (
        CheckConstraint("state IN ('pending','active','revoked')", name="session_state"),
        CheckConstraint("bearer_hash ~ '^[0-9a-f]{64}$'", name="session_hash"),
        CheckConstraint("generation >= 1 AND expires_at > created_at", name="session_bounds"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("admin_users.id", ondelete="RESTRICT"), index=True
    )
    bearer_hash: Mapped[str] = mapped_column(String(64), unique=True)
    generation: Mapped[int] = mapped_column(BigInteger)
    state: Mapped[str] = mapped_column(String(16), default="pending", server_default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    step_up_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AdminChallenge(db.Model):  # type: ignore[name-defined]
    __tablename__ = "admin_challenges"
    __table_args__ = (
        CheckConstraint("token_hash ~ '^[0-9a-f]{64}$'", name="challenge_hash"),
        CheckConstraint(
            "purpose IN ('password','invite','bootstrap','recovery')", name="challenge_purpose"
        ),
        CheckConstraint("generation >= 1 AND attempts BETWEEN 0 AND 5", name="challenge_bounds"),
        CheckConstraint(
            "(pending_totp_ciphertext IS NULL) = (pending_totp_key_id IS NULL)",
            name="challenge_factor_pair",
        ),
    )
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("admin_users.id", ondelete="RESTRICT"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    purpose: Mapped[str] = mapped_column(String(16))
    generation: Mapped[int] = mapped_column(BigInteger)
    attempts: Mapped[int] = mapped_column(default=0, server_default="0")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pending_totp_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary)
    pending_totp_key_id: Mapped[str | None] = mapped_column(String(64))
