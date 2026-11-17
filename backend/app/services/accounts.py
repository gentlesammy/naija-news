"""Persistent credential proofs; these functions never issue admin sessions."""

from __future__ import annotations

from datetime import UTC, datetime

from flask import current_app
from sqlalchemy import delete, select, text

from app.core.credentials import Keyring, matching_counter, recovery_codes, token_hash
from app.errors import Conflict, ServiceUnavailable
from app.extensions import db
from app.models.accounts import AdminRecoveryCode, AdminUser
from app.services.audit import AuditContext, record

ADMIN_MANAGEMENT_LOCK = 801001


def _keyring() -> Keyring:
    ring = current_app.extensions.get("admin_credential_keyring")
    if not isinstance(ring, Keyring):
        raise ServiceUnavailable("Credential keyring is not configured")
    return ring


def _clean() -> None:
    if db.session().in_transaction():
        raise Conflict("Credential operation requires a clean owning session")


def verify_totp(
    user_id: int, code: str, context: AuditContext, *, now: datetime | None = None
) -> bool:
    _clean()
    with db.session.begin():
        return verify_totp_in_transaction(user_id, code, context, now=now)


def verify_totp_in_transaction(
    user_id: int, code: str, context: AuditContext, *, now: datetime | None = None
) -> bool:
    if not db.session().in_transaction():
        raise Conflict("Credential helper requires an owning transaction")
    stamp = now or datetime.now(UTC)
    user = db.session.scalar(select(AdminUser).where(AdminUser.id == user_id).with_for_update())
    counter = None
    if (
        user is not None
        and user.status == "active"
        and user.totp_ciphertext is not None
        and user.totp_key_id is not None
        and (user.locked_until is None or user.locked_until <= stamp)
    ):
        try:
            secret = _keyring().decrypt(user.id, user.totp_key_id, user.totp_ciphertext)
        except ValueError:
            raise ServiceUnavailable("Encrypted credential is unavailable") from None
        counter = matching_counter(secret, code, stamp.timestamp(), user.last_totp_counter)
    if counter is not None and user is not None:
        user.last_totp_counter = counter
    record(
        "totp.accepted" if counter is not None else "totp.rejected",
        context,
        entity_id=user_id if user is not None else None,
        after={"outcome": "accepted" if counter is not None else "rejected"},
    )
    return counter is not None


def regenerate_recovery_codes(user_id: int, context: AuditContext) -> tuple[str, ...]:
    _clean()
    with db.session.begin():
        return regenerate_recovery_codes_in_transaction(user_id, context)


def regenerate_recovery_codes_in_transaction(
    user_id: int, context: AuditContext
) -> tuple[str, ...]:
    """Internal primitive; permission/SU enforcement arrives in Stages 8a.5-7."""
    if not db.session().in_transaction():
        raise Conflict("Credential helper requires an owning transaction")
    codes, hashes = recovery_codes()
    db.session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": ADMIN_MANAGEMENT_LOCK})
    user = db.session.scalar(select(AdminUser).where(AdminUser.id == user_id).with_for_update())
    if user is None or user.status != "active":
        raise Conflict("Account is unavailable")
    user.recovery_generation += 1
    db.session.execute(delete(AdminRecoveryCode).where(AdminRecoveryCode.user_id == user_id))
    db.session.add_all(
        AdminRecoveryCode(user_id=user.id, code_hash=digest, generation=user.recovery_generation)
        for digest in hashes
    )
    record(
        "recovery.regenerated",
        context,
        entity_id=user_id,
        after={"recovery_generation": user.recovery_generation},
    )
    return codes


def redeem_recovery_code(
    user_id: int, code: str, context: AuditContext, *, now: datetime | None = None
) -> bool:
    _clean()
    with db.session.begin():
        return redeem_recovery_code_in_transaction(user_id, code, context, now=now)


def redeem_recovery_code_in_transaction(
    user_id: int, code: str, context: AuditContext, *, now: datetime | None = None
) -> bool:
    if not db.session().in_transaction():
        raise Conflict("Credential helper requires an owning transaction")
    stamp = now or datetime.now(UTC)
    user = db.session.scalar(select(AdminUser).where(AdminUser.id == user_id).with_for_update())
    row = None
    if (
        user is not None
        and user.status == "active"
        and len(code) == 32
        and (user.locked_until is None or user.locked_until <= stamp)
    ):
        row = db.session.scalar(
            select(AdminRecoveryCode)
            .where(
                AdminRecoveryCode.user_id == user_id,
                AdminRecoveryCode.code_hash == token_hash(code),
                AdminRecoveryCode.generation == user.recovery_generation,
                AdminRecoveryCode.consumed_at.is_(None),
            )
            .with_for_update()
        )
    if row is not None:
        row.consumed_at = stamp
    record(
        "recovery.accepted" if row is not None else "recovery.rejected",
        context,
        entity_id=user_id if user is not None else None,
        after={"outcome": "accepted" if row is not None else "rejected"},
    )
    return row is not None
