"""Stages 8a.1-3 real storage, credential race, transaction and ACL acceptance."""

import secrets
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from flask_migrate import downgrade, upgrade
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.core.credentials import Keyring, totp_code
from app.extensions import db
from app.models.accounts import AdminRecoveryCode, AdminUser
from app.models.audit import AuditLog
from app.models.notifications import NotificationIntent
from app.services import accounts, audit, notifications
from tests.factories import create_article

pytestmark = pytest.mark.integration


@pytest.fixture
def owner(integration_app, clean_database):
    ring = Keyring("fixture", {"fixture": secrets.token_bytes(32)})
    integration_app.extensions["admin_credential_keyring"] = ring
    row = AdminUser(email="owner@example.test", role="owner")
    db.session.add(row)
    db.session.flush()
    secret = secrets.token_bytes(20)
    row.totp_key_id, row.totp_ciphertext = ring.encrypt(row.id, secret)
    row.password_hash = secrets.token_hex(32)
    row.status = "active"
    identifier = row.id
    db.session.commit()
    return identifier, secret


def context():
    return audit.AuditContext(request_id=str(uuid4()))


def test_storage_constraints_and_populated_migration_roundtrip(integration_app, clean_database):
    article = create_article()
    article_id = article.id
    db.session.commit()
    directory = str(Path(__file__).resolve().parents[2] / "migrations")
    try:
        downgrade(directory=directory, revision="c650001")
        assert (
            db.session.scalar(
                text("SELECT count(*) FROM articles WHERE id=:id"), {"id": article_id}
            )
            == 1
        )
        db.session.remove()
        upgrade(directory=directory)
        db.session.add(AdminUser(email="NOT-NORMALIZED@example.test", role="owner"))
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()
        db.session.add(AdminUser(email="user@example.test", role="root"))
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()
        assert db.session.scalar(select(func.count()).select_from(AdminUser)) == 0
        assert (
            db.session.scalar(
                text("SELECT count(*) FROM articles WHERE id=:id"), {"id": article_id}
            )
            == 1
        )
    finally:
        db.session.remove()
        upgrade(directory=directory)


@pytest.mark.parametrize("offset", [-1, 0, 1])
def test_totp_consumption_races_and_cross_flow_replay(integration_app, owner, offset):
    identifier, secret = owner
    stamp = datetime.now(UTC)
    code = totp_code(secret, int(stamp.timestamp() // 30) + offset)

    def consume():
        with integration_app.app_context():
            return accounts.verify_totp(identifier, code, context(), now=stamp)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: consume(), range(2)))
    assert sorted(results) == [False, True]
    assert not consume()  # Same primitive is shared by login and step-up.
    assert db.session.scalar(select(func.count()).select_from(AuditLog)) == 3


def test_recovery_generation_consumption_and_race(integration_app, owner):
    identifier, _ = owner
    codes = accounts.regenerate_recovery_codes(identifier, context())
    assert db.session.scalar(select(func.count()).select_from(AdminRecoveryCode)) == 10
    db.session.remove()

    def consume():
        with integration_app.app_context():
            return accounts.redeem_recovery_code(identifier, codes[0], context())

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _: consume(), range(2))) == [False, True]
    newer = accounts.regenerate_recovery_codes(identifier, context())
    assert db.session.scalar(select(func.count()).select_from(AdminRecoveryCode)) == 10
    db.session.remove()
    assert not accounts.redeem_recovery_code(identifier, codes[1], context())
    assert accounts.redeem_recovery_code(identifier, newer[0], context())


def test_audit_failure_rolls_back_consumed_totp(integration_app, owner, monkeypatch):
    identifier, secret = owner
    stamp = datetime.now(UTC)
    code = totp_code(secret, int(stamp.timestamp() // 30))
    real = accounts.record

    def failure(*args, **kwargs):
        real(*args, **kwargs)
        raise RuntimeError("owned injected audit failure")

    with monkeypatch.context() as patch:
        patch.setattr(accounts, "record", failure)
        with pytest.raises(RuntimeError, match="injected"):
            accounts.verify_totp(identifier, code, context(), now=stamp)
    assert accounts.verify_totp(identifier, code, context(), now=stamp)
    assert db.session.scalar(select(func.count()).select_from(AuditLog)) == 1


def test_nested_proofs_rollback_with_owner_and_unknown_attempt_audits(integration_app, owner):
    identifier, secret = owner
    stamp = datetime.now(UTC)
    code = totp_code(secret, int(stamp.timestamp() // 30))
    with pytest.raises(RuntimeError), db.session.begin():
        assert accounts.verify_totp_in_transaction(identifier, code, context(), now=stamp)
        raise RuntimeError("owning transaction rollback")
    assert accounts.verify_totp(identifier, code, context(), now=stamp)
    assert not accounts.verify_totp(identifier + 1000, code, context(), now=stamp)
    assert db.session.scalar(select(func.count()).select_from(AdminUser)) == 1
    assert db.session.scalar(select(func.count()).select_from(AuditLog)) == 2


def test_audit_intent_commit_rollback_idempotency_and_no_secret_fields(integration_app, owner):
    identifier, _ = owner
    event_id = str(uuid4())
    ctx = context()
    with db.session.begin():
        event = audit.record(
            "role.changed", ctx, entity_id=identifier, event_id=event_id, after={"role": "editor"}
        )
        notifications.register_intent(event, identifier)
        notifications.register_intent(event, identifier)
        assert (
            audit.record(
                "role.changed",
                ctx,
                entity_id=identifier,
                event_id=event_id,
                after={"role": "editor"},
            ).id
            == event.id
        )
        with db.engine.connect() as other:
            assert other.scalar(text("SELECT count(*) FROM notification_intents")) == 0
    assert db.session.scalar(select(func.count()).select_from(NotificationIntent)) == 1
    db.session.remove()
    with pytest.raises(ValueError, match="unsupported"), db.session.begin():
        audit.record("role.changed", context(), after={"password": "must-not-persist"})
    with pytest.raises(RuntimeError), db.session.begin():
        event = audit.record("role.changed", context(), entity_id=identifier)
        notifications.register_intent(event, identifier)
        raise RuntimeError("rollback")
    assert db.session.scalar(select(func.count()).select_from(NotificationIntent)) == 1


def test_lost_enqueue_expired_lease_and_bounded_attempts(integration_app, owner):
    identifier, _ = owner
    with db.session.begin():
        event = audit.record("account.locked", context(), entity_id=identifier)
        notifications.register_intent(event, identifier)
    stamp = datetime.now(UTC) + timedelta(seconds=1)
    claims = notifications.claim_pending(now=stamp)
    assert len(claims) == 1
    assert not notifications.claim_pending(now=stamp)
    later = notifications.claim_pending(now=stamp + timedelta(seconds=61))
    assert later and later[0][1] != claims[0][1]
    assert not notifications.finish_attempt(
        *claims[0], sent=True, now=stamp + timedelta(seconds=62)
    )
    for n in range(2, 6):
        notifications.claim_pending(now=stamp + timedelta(seconds=61 * n))
    row = db.session.get(NotificationIntent, claims[0][0])
    assert row.attempts == 5 and row.state == "failed"


def test_intent_retry_completion_and_expiry(integration_app, owner):
    identifier, _ = owner
    with db.session.begin():
        event = audit.record("factor.reset", context(), entity_id=identifier)
        notifications.register_intent(event, identifier)
    stamp = datetime.now(UTC) + timedelta(seconds=1)
    first = notifications.claim_pending(now=stamp)[0]
    assert notifications.finish_attempt(*first, sent=False, now=stamp)
    assert notifications.claim_pending(now=stamp + timedelta(seconds=4)) == []
    second = notifications.claim_pending(now=stamp + timedelta(seconds=5))[0]
    assert notifications.finish_attempt(*second, sent=True, now=stamp + timedelta(seconds=6))
    assert not notifications.finish_attempt(*second, sent=True, now=stamp + timedelta(seconds=7))
    assert not notifications.claim_pending(now=stamp + timedelta(days=2))


def test_runtime_login_role_cannot_mutate_audit(integration_app, owner):
    _identifier, _ = owner
    role = "admin_acl_" + secrets.token_hex(6)
    password = secrets.token_hex(24)
    # Role identity and password are generated only in this disposable cluster.
    import psycopg
    from psycopg import sql

    owner_url = db.engine.url.set(drivername="postgresql")
    script = Path("/infra/postgres/provision-admin-runtime.sql")
    if not script.exists():
        script = Path(__file__).resolve().parents[3] / "infra/postgres/provision-admin-runtime.sql"
    database_url = db.engine.url
    try:
        with psycopg.connect(
            owner_url.render_as_string(hide_password=False), autocommit=True
        ) as admin:
            admin.execute(
                sql.SQL(
                    "CREATE ROLE {} NOLOGIN NOSUPERUSER NOCREATEDB "
                    "NOCREATEROLE NOINHERIT NOBYPASSRLS"
                ).format(sql.Identifier(role))
            )
        environment = {"PGPASSWORD": database_url.password or ""}
        import os
        import shutil

        psql = shutil.which("psql")
        assert psql is not None, "Install PostgreSQL client tools for the ACL acceptance case"
        # Fixed executable and argv target only the disposable test database.
        result = subprocess.run(  # noqa: S603 - generated role, validated disposable fixture URLs
            [
                psql,
                "-h",
                database_url.host,
                "-U",
                database_url.username,
                "-d",
                database_url.database,
                "-v",
                "runtime_role=" + role,
                "-f",
                str(script),
            ],
            env={**os.environ, **environment},
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stderr
        with psycopg.connect(
            owner_url.render_as_string(hide_password=False), autocommit=True
        ) as admin:
            admin.execute(
                sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(
                    sql.Identifier(role), sql.Literal(password)
                )
            )
        runtime = create_engine(database_url.set(username=role, password=password))
        try:
            with runtime.begin() as conn:
                assert not conn.scalar(
                    text("SELECT rolsuper FROM pg_roles WHERE rolname=current_user")
                )
                conn.execute(
                    text(
                        "INSERT INTO audit_log (id,action,before,after,request_id) "
                        "VALUES (:id,'login.failure','{}','{}','fixture')"
                    ),
                    {"id": str(uuid4())},
                )
                assert conn.scalar(text("SELECT count(*) FROM audit_log")) == 1
            for command in [
                "UPDATE audit_log SET action='changed'",
                "DELETE FROM audit_log",
                "TRUNCATE audit_log",
                "ALTER TABLE audit_log ADD COLUMN stolen int",
            ]:
                with pytest.raises(DBAPIError), runtime.begin() as conn:
                    conn.execute(text(command))
            # NOINHERIT alone is insufficient: membership permits SET ROLE.
            # Re-provisioning must refuse even an otherwise harmless membership.
            parent = role + "_parent"
            with psycopg.connect(
                owner_url.render_as_string(hide_password=False), autocommit=True
            ) as admin:
                admin.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(parent)))
                try:
                    admin.execute(
                        sql.SQL("GRANT {} TO {}").format(
                            sql.Identifier(parent), sql.Identifier(role)
                        )
                    )
                    # Same trusted executable/arguments, now checking unsafe reuse.
                    rejected = subprocess.run(  # noqa: S603 - fixed argv from the disposable fixture
                        result.args,
                        env={**os.environ, **environment},
                        capture_output=True,
                        text=True,
                    )
                    assert rejected.returncode != 0
                    assert "no memberships" in rejected.stderr
                finally:
                    admin.execute(
                        sql.SQL("REVOKE {} FROM {}").format(
                            sql.Identifier(parent), sql.Identifier(role)
                        )
                    )
                    admin.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(parent)))
            owned_database = role + "_db"
            with psycopg.connect(
                owner_url.render_as_string(hide_password=False), autocommit=True
            ) as admin:
                admin.execute(
                    sql.SQL("CREATE DATABASE {} OWNER {}").format(
                        sql.Identifier(owned_database), sql.Identifier(role)
                    )
                )
                try:
                    # Database ownership implies pg_database_owner powers even
                    # when the role owns no application tables or memberships.
                    rejected = subprocess.run(  # noqa: S603 - same trusted disposable fixture argv
                        result.args,
                        env={**os.environ, **environment},
                        capture_output=True,
                        text=True,
                    )
                    assert rejected.returncode != 0
                    assert "non-owning" in rejected.stderr
                finally:
                    admin.execute(
                        sql.SQL("DROP DATABASE {}").format(sql.Identifier(owned_database))
                    )
        finally:
            runtime.dispose()
    finally:
        db.session.remove()
        with psycopg.connect(
            owner_url.render_as_string(hide_password=False), autocommit=True
        ) as admin:
            admin.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role)))
            admin.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))
