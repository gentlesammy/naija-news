"""Synthetic proved identities only; shared by the Stage 8a.4-5 test modules."""

import secrets
from uuid import uuid4

import pytest
from flask_smorest import Blueprint

from app.core.credentials import Keyring
from app.extensions import db, redis_client
from app.models.accounts import AdminUser
from app.services import admin_security as security
from app.services import sessions
from app.services.audit import AuditContext

ORIGIN = "https://admin.example.test"


def context():
    return AuditContext(uuid4().hex, ip="192.0.2.1", user_agent="Firefox fixture")


@pytest.fixture
def admin_state(integration_app, clean_database):
    integration_app.config["ADMIN_ORIGIN"] = ORIGIN
    # The owning runner supplies isolated Redis; only this test namespace is removed.
    keys = list(redis_client.scan_iter("admin:v1:*"))
    if keys:
        redis_client.delete(*keys)
    ring = Keyring("test", {"test": secrets.token_bytes(32)})
    result = {}
    for role in ["viewer", "editor", "owner"]:
        user = AdminUser(
            email=role + "@example.test", role=role, password_hash=secrets.token_hex(32)
        )
        db.session.add(user)
        db.session.flush()
        user.totp_key_id, user.totp_ciphertext = ring.encrypt(user.id, secrets.token_bytes(20))
        user.status = "active"
        result[role] = user.id
    db.session.commit()
    return result


@pytest.fixture
def guarded_routes(integration_app, admin_state):
    blueprint = Blueprint("admin_probe", __name__, url_prefix="/api/v1/admin/probe")
    cases = {
        "read": ("GET", "account.read_self"),
        "self": ("POST", "session.revoke_self"),
        "owner_read": ("GET", "admin.list"),
        "owner_write": ("PATCH", "admin.manage"),
        "password": ("POST", "auth.password"),
        "complete": ("POST", "auth.complete"),
        "enrol": ("POST", "auth.enrol"),
    }
    for name, (method, permission) in cases.items():

        def probe():
            return {"data": {"accepted": True}, "meta": {}}

        view = security.requires(permission)(probe)
        if permission in security.STEP_UP:
            view = security.requires_step_up(view)
        blueprint.add_url_rule("/" + name, endpoint=name, view_func=view, methods=[method])
    integration_app.register_blueprint(blueprint)
    security.validate_registration(integration_app)
    return integration_app.test_client()


def issued(user_id):
    return sessions.issue(user_id, context())
