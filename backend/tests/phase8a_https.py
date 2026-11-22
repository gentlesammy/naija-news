"""Disposable HTTPS lab entry points. Synthetic secrets use private stdin/stdout."""

from __future__ import annotations

import base64
import json
import os
import re
import secrets
import socket
import subprocess
import sys
from datetime import timedelta
from urllib.parse import urlsplit
from uuid import uuid4

from flask import Flask
from flask_migrate import upgrade
from redis import Redis
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url

from app import create_app
from app.config import DevelopmentConfig
from app.core.credentials import hash_password, token_hash
from app.extensions import db, redis_client
from app.models.accounts import AdminSession, AdminUser
from app.models.notifications import NotificationIntent
from app.services import accounts, admin_accounts, sessions
from app.services.audit import AuditContext

DATABASE = "phase8a_https"
RUNTIME_ROLE = "lab_runtime"
MIGRATOR_ROLE = "lab_migrator"
IDENTITY = text("SELECT current_database(), current_user, host(inet_server_addr())")


def target(database: str, role: str) -> None:
    url = make_url(database)
    redis_url = urlsplit(os.environ["REDIS_URL"])
    if not (
        re.fullmatch(r"naijanews-admin-[0-9a-f]{12}", os.environ["ADMIN_LAB_PROJECT"])
        and url.drivername == "postgresql+psycopg"
        and (url.host, url.port, url.database, url.username) == ("postgres", 5432, DATABASE, role)
        and url.password
        and re.fullmatch(r"[0-9a-f]{48}", url.password)
        and (redis_url.scheme, redis_url.hostname, redis_url.port, redis_url.path)
        == ("redis", "redis", 6379, "/0")
        and re.fullmatch(r"[0-9a-f]{48}", redis_url.password or "")
        and re.fullmatch(r"https://127\.0\.0\.1:[0-9]+", os.environ["ADMIN_ORIGIN"])
    ):
        raise RuntimeError("The admin fixture requires its owned disposable Compose targets")


def verify_identity(connection, role: str) -> None:
    identity = connection.execute(IDENTITY).one()
    if tuple(identity) != (DATABASE, role, socket.gethostbyname("postgres")):
        raise RuntimeError("Unexpected lab database identity")


def fixture_app(*, migrator_url: str | None = None, ingress: bool = False) -> Flask:
    database = migrator_url or os.environ["DATABASE_URL"]
    target(database, MIGRATOR_ROLE if migrator_url else RUNTIME_ROLE)
    config = DevelopmentConfig.CELERY
    app = create_app(
        "development",
        {
            "DEBUG": False,
            "SQLALCHEMY_DATABASE_URI": database,
            "ADMIN_TRUSTED_INGRESS_PEERS": (socket.gethostbyname("ingress"),) if ingress else (),
            "CELERY": {
                **config,
                "beat_schedule": {
                    "recover-admin-notifications": config["beat_schedule"][
                        "recover-admin-notifications"
                    ]
                },
            },
        },
    )
    if ingress:
        # Exercise the normal committed outbox with the broker wake-up lost.
        def lost_enqueue() -> None:
            raise RuntimeError("Synthetic lost admin notification enqueue")

        app.extensions["admin_notification_wakeup"] = lost_enqueue
    return app


def serve() -> Flask:
    return fixture_app(ingress=True)


def verify_runtime() -> None:
    with db.engine.connect() as connection:
        verify_identity(connection, RUNTIME_ROLE)
        permissions = connection.execute(
            text(
                "SELECT rolsuper OR rolcreaterole OR rolcreatedb OR rolbypassrls OR rolinherit,"
                " has_table_privilege('audit_log','SELECT')"
                " AND has_table_privilege('audit_log','INSERT'),"
                " has_table_privilege('audit_log','UPDATE'),"
                " has_table_privilege('audit_log','DELETE'),"
                " (SELECT version_num FROM alembic_version)"
                " FROM pg_roles WHERE rolname = current_user"
            )
        ).one()
        if tuple(permissions) != (False, True, False, False, "c880001"):
            raise RuntimeError("Unexpected migration head or runtime audit grants")


def prepare() -> dict[str, object]:
    url = os.environ["ADMIN_LAB_MIGRATOR_URL"]
    app = fixture_app(migrator_url=url)
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            verify_identity(connection, MIGRATOR_ROLE)
            count = connection.scalar(
                text("SELECT count(*) FROM pg_tables WHERE schemaname = 'public'")
            )
            if count != 0:
                raise RuntimeError("Prepare requires an empty owned schema")
        with Redis.from_url(os.environ["REDIS_URL"], socket_timeout=2) as redis:
            if redis.dbsize() != 0:
                raise RuntimeError("Prepare requires an empty owned Redis database")
    finally:
        engine.dispose()
    with app.app_context():
        upgrade(directory="/app/migrations")
    parsed = make_url(url)
    psql_env = {
        "PATH": os.environ["PATH"],
        "PGHOST": "postgres",
        "PGPORT": "5432",
        "PGDATABASE": DATABASE,
        "PGUSER": MIGRATOR_ROLE,
        "PGPASSWORD": parsed.password or "",
    }
    subprocess.run(
        [
            "/usr/bin/psql",
            "-X",
            "-q",
            "-v",
            "ON_ERROR_STOP=1",
            "-v",
            "runtime_role=lab_runtime",
            "-f",
            "/infra/postgres/provision-admin-runtime.sql",
        ],
        env=psql_env,
        stdout=subprocess.DEVNULL,
        check=True,
        timeout=30,
    )
    target(os.environ["DATABASE_URL"], RUNTIME_ROLE)
    runtime_password = make_url(os.environ["DATABASE_URL"]).password
    if runtime_password != os.environ["ADMIN_LAB_RUNTIME_PASSWORD"]:
        raise RuntimeError("Runtime role credentials do not match")
    with create_engine(url).begin() as connection:
        verify_identity(connection, MIGRATOR_ROLE)
        # The target guard accepts only a fixed role name and a generated hex password.
        connection.exec_driver_sql(f"ALTER ROLE lab_runtime LOGIN PASSWORD '{runtime_password}'")
    runtime = fixture_app()
    with runtime.app_context():
        verify_runtime()
        email = "primary-owner@example.test"
        password = new_password()
        proof = admin_accounts.bootstrap(email, password, AuditContext(uuid4().hex))
    return {"email": email, "password": password, "setup": proof, "migration": "c880001"}


def new_password() -> str:
    return secrets.token_urlsafe(36)


def seed(payload: dict[str, str]) -> dict[str, object]:
    name, role = payload["name"], payload["role"]
    if not re.fullmatch(r"(?:race|lockout)-[a-z-]{1,25}", name) or role not in {"viewer", "owner"}:
        raise RuntimeError("Invalid synthetic account request")
    password = new_password()
    key = secrets.token_bytes(20)
    with db.session.begin():
        user = AdminUser(email=f"{name}@example.test", role=role, status="pending")
        db.session.add(user)
        db.session.flush()
        user.password_hash = hash_password(password)
        user.totp_key_id, user.totp_ciphertext = accounts._keyring().encrypt(user.id, key)
        user.status = "active"
        user_id = user.id
    codes = accounts.regenerate_recovery_codes(user_id, AuditContext(uuid4().hex))
    return {
        "id": user_id,
        "email": f"{name}@example.test",
        "password": password,
        "key": base64.b32encode(key).decode("ascii"),
        "recovery": codes[0],
    }


def age(payload: dict[str, str]) -> dict[str, bool]:
    bearer = payload["bearer"]
    if not sessions.TOKEN_PATTERN.fullmatch(bearer):
        raise RuntimeError("Invalid synthetic session")
    digest = token_hash(bearer)
    with db.session.begin():
        row = db.session.scalar(
            select(AdminSession)
            .join(AdminUser)
            .where(AdminSession.bearer_hash == digest, AdminUser.email.endswith("@example.test"))
        )
        if row is None or row.state != "active":
            raise RuntimeError("Expected an active synthetic session")
        now = sessions.now()
        if payload["deadline"] == "step-up":
            if row.step_up_at is None:
                raise RuntimeError("Expected verified synthetic session")
            row.step_up_at = now - timedelta(minutes=5, seconds=1)
        elif payload["deadline"] == "idle":
            redis_client.client.zadd(
                "admin:v1:sessions:expiry", {digest: sessions.milliseconds(now) - 1}, xx=True
            )
        else:
            raise RuntimeError("Unknown synthetic deadline")
    return {"aged": True}


def state() -> dict[str, object]:
    with db.engine.connect() as connection:
        events = connection.execute(
            text("SELECT action, count(*) FROM audit_log GROUP BY action")
        ).all()
        trusted_ips = (
            connection.execute(
                text("SELECT DISTINCT ip FROM audit_log WHERE action = 'login.success'")
            )
            .scalars()
            .all()
        )
        owner_count = connection.scalar(
            text("SELECT count(*) FROM admin_users WHERE role='owner' AND status='active'")
        )
    notice = db.session.execute(
        select(NotificationIntent.state, NotificationIntent.attempts)
        .where(NotificationIntent.payload["action"].as_string() == "invite.created")
        .order_by(NotificationIntent.created_at, NotificationIntent.id)
        .limit(1)
    ).first()
    return {
        "audit": dict(events),
        "login_ips": trusted_ips,
        "owners": owner_count,
        "notice": list(notice) if notice else None,
        "broker_depth": redis_client.client.llen("celery"),
        "provider_failures": int(redis_client.client.get("phase8a:mail:failed") or 0),
        "provider_deliveries": int(redis_client.client.scard("phase8a:mail:delivered")),
    }


def main() -> None:
    operation = sys.argv[1]
    if operation == "prepare":
        result = prepare()
    else:
        with fixture_app().app_context():
            verify_runtime()
            if operation == "seed":
                result = seed(json.load(sys.stdin))
            elif operation == "age":
                result = age(json.load(sys.stdin))
            elif operation == "state":
                result = state()
            else:
                raise RuntimeError("Unknown fixture operation")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
