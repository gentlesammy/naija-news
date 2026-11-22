"""Real outbox transactions, existing account producers, and fake delivery."""

import secrets
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from flask_migrate import downgrade, upgrade
from sqlalchemy import select, text

from app.core.credentials import Keyring
from app.extensions import db
from app.models.accounts import AdminUser
from app.models.audit import AuditLog
from app.models.notifications import NotificationIntent
from app.services import admin_accounts, admin_security, notifications
from app.services.audit import AuditContext, record
from tests.integration.admin_fixtures import ORIGIN
from tests.integration.test_admin_accounts import PASSWORD, active, audit, code, context, principal
from tests.integration.test_admin_accounts import lifecycle as lifecycle

pytestmark = pytest.mark.integration


class Mailbox:
    def __init__(self):
        self.messages = []
        self.fail = False

    def send(self, message):
        assert not db.session().in_transaction()
        if self.fail:
            raise RuntimeError("synthetic provider failure")
        self.messages.append(message)


@pytest.fixture
def delivery(lifecycle):
    app, clock = lifecycle
    app.config["ADMIN_NOTIFICATION_PROVIDER"] = "console"
    box = Mailbox()
    app.extensions["admin_mail"] = box
    wakeups = []
    app.extensions["admin_notification_wakeup"] = lambda: wakeups.append("wake")
    return app, clock, box, wakeups


def test_savepoints_deduplicate_and_wake_only_after_outer_commit(delivery):
    _, _, box, wakeups = delivery
    owner_id, _, _ = active()
    with db.session.begin():
        with db.session.begin_nested():
            event = record("account.locked", audit(), entity_id=owner_id)
            notifications.register_intent(event, owner_id)
            notifications.register_intent(event, owner_id)
        assert wakeups == []
        with pytest.raises(RuntimeError), db.session.begin_nested():
            rolled_back = record("invite.created", audit(), entity_id=owner_id)
            notifications.register_intent(rolled_back, owner_id)
            raise RuntimeError("savepoint rollback")
    assert wakeups == ["wake"]
    with pytest.raises(RuntimeError), db.session.begin():
        event = record("factor.reset", audit(), entity_id=owner_id)
        notifications.register_intent(event, owner_id)
        raise RuntimeError("root rollback")
    assert wakeups == ["wake"]
    assert notifications.dispatch_pending() == 1
    assert notifications.dispatch_pending() == 0
    assert [mail.action for mail in box.messages] == ["account.locked"]


def test_all_account_alerts_and_historical_owner_scope(delivery):
    app, clock, box, wakeups = delivery
    owner_id, owner_email, _ = active()
    target_id, target_email, factor = active()
    observer_id, observer_email, _ = active("viewer")
    _, owner = principal(owner_id)
    admin_accounts.invite(owner, "invitee@example.test", "viewer", audit())
    admin_accounts.manage(owner, target_id, {"role": "editor"}, audit())
    admin_accounts.manage(owner, observer_id, {"reset_factor": True}, audit())
    for _ in range(5):
        admin_security.record_failure(observer_email, audit(), stamp=clock[0])
    app.extensions["admin_country_lookup"] = {"8.8.8.8": "NG", "1.1.1.1": "GB"}.get
    for ip in ("8.8.8.8", "10.0.0.1", "8.8.8.8", "1.1.1.1", "1.1.1.1"):
        clock[0] += timedelta(seconds=31)
        challenge = admin_accounts.login(target_email, PASSWORD, context(), audit()).preauth
        admin_accounts.complete(code(factor), challenge, AuditContext(uuid4().hex, ip=ip))
    assert len(wakeups) == 5
    assert notifications.dispatch_pending() == 7
    primary = {mail.action for mail in box.messages if mail.recipient == owner_email}
    assert primary == {
        "invite.created",
        "role.changed",
        "factor.reset",
        "account.locked",
        "login.country_changed",
    }
    assert {mail.action for mail in box.messages if mail.recipient == target_email} == {
        "invite.created",
        "role.changed",
    }
    assert not any(
        mail.recipient in {observer_email, "invitee@example.test"} for mail in box.messages
    )
    country = next(mail for mail in box.messages if mail.action == "login.country_changed")
    assert "NG to GB" in country.text and "https://db-ip.com" in country.text
    assert "1.1.1.1" not in country.text and target_email not in country.text
    assert db.session.get(AdminUser, target_id).last_country == "GB"


def test_delivery_rechecks_disabled_recipients_and_reserves_later_actions(delivery):
    _, _, box, _ = delivery
    identifier, _, _ = active()
    with db.session.begin():
        event = record("role.changed", audit(), entity_id=identifier)
        notifications.register_intent(event, identifier)
        db.session.get(AdminUser, identifier).status = "disabled"
        event.action = "publisher.disabled"
        with pytest.raises(ValueError, match="Unsupported"):
            notifications.register_intent(event, identifier)
        event.action = "role.changed"
    assert notifications.dispatch_pending() == 0
    assert not box.messages
    assert db.session.scalar(select(NotificationIntent.state)) == "skipped"


def test_lost_wakeup_retry_and_stale_lease_use_one_delivery_id(delivery, caplog):
    app, _, box, _ = delivery
    owner_id, _, _ = active()

    def unavailable():
        raise RuntimeError("synthetic broker diagnostic")

    app.extensions["admin_notification_wakeup"] = unavailable
    with db.session.begin():
        event = record("account.locked", audit(), entity_id=owner_id)
        notifications.register_intent(event, owner_id)
    assert "admin_notification_wakeup_failed" in caplog.text
    assert "synthetic broker diagnostic" not in caplog.text
    box.fail = True
    assert notifications.dispatch_pending() == 0
    with db.session.begin():
        row = db.session.scalar(select(NotificationIntent))
        assert row.attempts == 1 and row.state == "pending"
        assert row.due_at > datetime.now(UTC)
        row.due_at = datetime.now(UTC) - timedelta(seconds=1)
        delivery_id = row.id
    stamp = datetime.now(UTC)
    [(identifier, stale)] = notifications.claim_pending(limit=1, now=stamp)
    assert notifications.claim_pending(limit=1, now=stamp) == []
    with db.session.begin():
        db.session.get(NotificationIntent, identifier).lease_until = stamp - timedelta(seconds=1)
    box.fail = False
    assert notifications.dispatch_pending() == 1
    assert not notifications.finish_attempt(identifier, stale, sent=False)
    assert [mail.delivery_id for mail in box.messages] == [delivery_id]
    assert db.session.get(NotificationIntent, identifier).attempts == 3


@pytest.mark.parametrize("end", ["sent", "revoked", "replaced", "accepted", "expired", "failed"])
def test_private_invite_ciphertext_never_leaks_and_is_scrubbed(delivery, end, caplog):
    app, clock, box, _ = delivery
    app.extensions["admin_invite_delivery_keyring"] = Keyring(
        "delivery", {"delivery": secrets.token_bytes(32)}
    )
    owner_id, owner_email, _ = active()
    _, owner = principal(owner_id)
    invitee = "private@example.test"
    invite = admin_accounts.invite(owner, invitee, "viewer", audit()).data
    proof = invite["token"]
    with db.session.begin():
        private = db.session.scalar(
            select(NotificationIntent).where(NotificationIntent.invite_id == invite["id"])
        )
        delivery_id = private.id
        assert private.invite_ciphertext and proof.encode() not in private.invite_ciphertext
        assert proof not in str(private.payload)
        assert proof not in str(db.session.get(AuditLog, private.event_id).after)
    if end == "revoked":
        admin_accounts.revoke_invite(owner, invite["id"], audit())
    elif end == "replaced":
        admin_accounts.invite(owner, invitee, "viewer", audit())
    elif end == "accepted":
        admin_accounts.accept_invite(proof, PASSWORD, context(), audit())
    elif end == "expired":
        from app.models.accounts import AdminInvite

        with db.session.begin():
            row = db.session.get(AdminInvite, invite["id"])
            row.created_at = clock[0] - timedelta(days=2)
            row.expires_at = clock[0] - timedelta(days=1)
    elif end == "failed":
        box.fail = True
        with db.session.begin():
            db.session.get(NotificationIntent, delivery_id).attempts = 4
    notifications.dispatch_pending()
    private_messages = [mail for mail in box.messages if mail.delivery_id == delivery_id]
    if end == "sent":
        [message] = private_messages
        assert message.recipient == invitee and f"/admin/invite#token={proof}" in message.text
    else:
        assert not private_messages
    assert not any(proof in mail.text for mail in box.messages if mail.recipient == owner_email)
    assert proof not in caplog.text
    row = db.session.get(NotificationIntent, delivery_id)
    expected = end if end in {"sent", "failed"} else "skipped"
    assert row.state == expected and row.invite_ciphertext is None and row.invite_key_id is None


def test_country_baseline_and_notice_roll_back_with_failed_activation(delivery, monkeypatch):
    app, _clock, _, wakeups = delivery
    identifier, email, factor = active()
    app.extensions["admin_country_lookup"] = lambda _: "GB"
    with db.session.begin():
        db.session.get(AdminUser, identifier).last_country = "NG"
    pending = admin_accounts.login(email, PASSWORD, context(), audit()).preauth
    original = notifications.register_intent

    def fail(event, recipient):
        original(event, recipient)
        raise RuntimeError("synthetic write failure")

    monkeypatch.setattr(notifications, "register_intent", fail)
    with pytest.raises(RuntimeError, match="synthetic"):
        admin_accounts.complete(code(factor), pending, AuditContext(uuid4().hex, ip="1.1.1.1"))
    assert db.session.get(AdminUser, identifier).last_country == "NG"
    assert (
        db.session.scalar(select(AuditLog.id).where(AuditLog.action == "login.country_changed"))
        is None
    )
    assert db.session.scalar(select(NotificationIntent.id)) is None
    assert wakeups == []


def test_notification_migration_roundtrip_retains_audit_and_owner_outbox(delivery):
    app, _, _, _ = delivery
    app.extensions["admin_invite_delivery_keyring"] = Keyring(
        "delivery", {"delivery": secrets.token_bytes(32)}
    )
    identifier, _, _ = active()
    _, owner = principal(identifier)
    admin_accounts.invite(owner, "roundtrip@example.test", "viewer", audit())
    directory = str(app.config["MIGRATIONS_DIR"])
    try:
        downgrade(directory=directory, revision="c860001")
        with db.session.begin():
            assert (
                db.session.execute(text("SELECT count(*) FROM notification_intents")).scalar_one()
                == 1
            )
            assert db.session.execute(text("SELECT count(*) FROM admin_invites")).scalar_one() == 1
            assert (
                db.session.execute(
                    text("SELECT count(*) FROM audit_log WHERE action='invite.created'")
                ).scalar_one()
                == 1
            )
    finally:
        upgrade(directory=directory, revision="head")
    assert db.session.scalar(select(NotificationIntent.recipient_id)) == identifier


def test_login_country_uses_socket_peer_or_the_exact_trusted_header(delivery):
    app, clock, box, _ = delivery
    identifier, email, factor = active()
    app.extensions["admin_country_lookup"] = {"8.8.8.8": "US", "1.1.1.1": "GB"}.get
    prefix = "/api/v1/admin/auth"

    def login(peer, supplied):
        clock[0] += timedelta(seconds=61)
        client = app.test_client()
        base = {"base_url": ORIGIN, "environ_overrides": {"REMOTE_ADDR": peer}}
        headers = {"Origin": ORIGIN, "X-Forwarded-For": "1.1.1.1", "X-Admin-Client-IP": supplied}
        csrf = client.get(prefix + "/csrf", headers=headers, **base)
        assert csrf.status_code == 200
        headers["X-CSRF-Token"] = csrf.json["data"]["csrf_token"]
        first = client.post(
            prefix + "/login", headers=headers, json={"email": email, "password": PASSWORD}, **base
        )
        assert first.status_code == 200
        headers["X-CSRF-Token"] = first.json["data"]["csrf_token"]
        second = client.post(prefix + "/totp", headers=headers, json={"code": code(factor)}, **base)
        assert second.status_code == 200

    login("8.8.8.8", "1.1.1.1")
    with db.session.begin():
        assert db.session.get(AdminUser, identifier).last_country == "US"
        assert db.session.scalar(select(NotificationIntent.id)) is None
    app.config["ADMIN_TRUSTED_INGRESS_PEERS"] = ("10.0.0.2",)
    login("10.0.0.2", "1.1.1.1")
    assert notifications.dispatch_pending() == 1
    assert "US to GB" in box.messages[0].text


def test_celery_recovery_task_delivers_committed_intent_without_enqueue(delivery):
    app, _, box, _ = delivery
    owner, _, _ = active()
    app.extensions["admin_notification_wakeup"] = lambda: None
    with db.session.begin():
        event = record("account.locked", audit(), entity_id=owner)
        notifications.register_intent(event, owner)
    celery = app.extensions["celery"]
    celery.loader.import_default_modules()
    assert celery.tasks[notifications.TASK_NAME].apply().get() == 1
    assert celery.tasks[notifications.TASK_NAME].apply().get() == 0
    assert [message.action for message in box.messages] == ["account.locked"]
