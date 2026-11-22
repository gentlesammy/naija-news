"""Real PostgreSQL/Redis account journeys, single-use races and failure boundaries."""

import base64
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError

from app.core import admin_store
from app.core.credentials import Keyring, hash_password, token_hash, totp_code
from app.errors import AdminUnavailable, Conflict, Forbidden, Unauthorized
from app.extensions import db, redis_client
from app.models.accounts import AdminChallenge, AdminInvite, AdminSession, AdminUser
from app.models.audit import AuditLog
from app.models.notifications import NotificationIntent
from app.services import admin_accounts as accounts
from app.services import admin_security as security
from app.services import sessions
from app.services.audit import AuditContext
from tests.contracts import validate_response
from tests.integration.admin_fixtures import ORIGIN

pytestmark = pytest.mark.integration
PREFIX = "/api/v1/admin"
PASSWORD = "Synthetic zebras dance " + secrets.token_hex(6)


def audit():
    return AuditContext(uuid4().hex, ip="192.0.2.9", user_agent="Firefox synthetic")


@pytest.fixture
def lifecycle(integration_app, clean_database, monkeypatch):
    integration_app.config["ADMIN_ORIGIN"] = ORIGIN
    integration_app.extensions["admin_credential_keyring"] = Keyring(
        "test", {"test": secrets.token_bytes(32)}
    )
    keys = list(redis_client.scan_iter("admin:v1:*"))
    if keys:
        redis_client.delete(*keys)
    clock = [sessions.now().replace(second=2, microsecond=0)]
    monkeypatch.setattr(sessions, "now", lambda: clock[0])
    # The HTTP cookie helper uses wall time, so keep initial fixture time current.
    return integration_app, clock


def context():
    return security.create_preauth()


def code(secret, offset=0):
    raw = base64.b32decode(secret) if isinstance(secret, str) else secret
    return totp_code(raw, int(sessions.now().timestamp() // 30) + offset)


def active(role="owner", email=None):
    raw = secrets.token_bytes(20)
    with db.session.begin():
        user = AdminUser(
            email=email or f"{uuid4().hex}@example.test",
            role=role,
            password_hash=hash_password(PASSWORD),
            status="pending",
        )
        db.session.add(user)
        db.session.flush()
        ring = accounts.accounts._keyring()
        user.totp_key_id, user.totp_ciphertext = ring.encrypt(user.id, raw)
        user.status = "active"
        identifier, email = user.id, user.email
    return identifier, email, raw


def principal(user_id, *, fresh=True):
    reservation, authority = sessions.issue(user_id, audit())
    if fresh:
        with db.session.begin():
            db.session.get(AdminSession, authority.handle).step_up_at = sessions.now()
        authority = sessions.authenticate(reservation.bearer)
    return reservation, authority


def post(client, path, csrf, data):
    return client.post(
        PREFIX + path, base_url=ORIGIN, headers={"Origin": ORIGIN, "X-CSRF-Token": csrf}, json=data
    )


def bootstrap_http(app):
    token = accounts.bootstrap("first@example.test", PASSWORD, audit())
    client = app.test_client()
    csrf = client.get(PREFIX + "/auth/csrf", base_url=ORIGIN).json["data"]["csrf_token"]
    response = post(client, "/auth/enrolment/start", csrf, {"token": token, "password": PASSWORD})
    assert response.status_code == 200, response.json
    setup = response.json["data"]
    assert "__Host-session=" not in str(response.headers)
    response = post(
        client, "/auth/enrolment/confirm", setup["csrf_token"], {"code": code(setup["secret"])}
    )
    assert response.status_code == 200, response.json
    validate_response(
        response,
        PREFIX + "/auth/enrolment/confirm",
        method="post",
        spec=app.extensions["admin_openapi"],
    )
    return client, setup["secret"], response.json["data"]["recovery_codes"]


def test_bootstrap_password_totp_step_up_logout_http_and_contract(lifecycle):
    app, clock = lifecycle
    client, secret, codes = bootstrap_http(app)
    assert len(codes) == len(set(codes)) == 10
    assert client.get(PREFIX + "/auth/me", base_url=ORIGIN).status_code == 401
    with pytest.raises(Conflict):
        accounts.bootstrap("second@example.test", PASSWORD, audit())
    csrf = client.get(PREFIX + "/auth/csrf", base_url=ORIGIN).json["data"]["csrf_token"]
    login = post(
        client, "/auth/login", csrf, {"email": " FIRST@example.test ", "password": PASSWORD}
    )
    assert login.status_code == 200, login.json
    validate_response(
        login, PREFIX + "/auth/login", method="post", spec=app.extensions["admin_openapi"]
    )
    challenge_csrf = login.json["data"]["csrf_token"]
    assert challenge_csrf != csrf
    assert client.get(PREFIX + "/auth/me", base_url=ORIGIN).status_code == 401
    # Enrolment code cannot be replayed for login.
    assert post(client, "/auth/totp", challenge_csrf, {"code": code(secret)}).status_code == 401
    clock[0] += timedelta(seconds=30)
    logged = post(client, "/auth/totp", challenge_csrf, {"code": code(secret)})
    assert logged.status_code == 200, logged.json
    validate_response(
        logged, PREFIX + "/auth/totp", method="post", spec=app.extensions["admin_openapi"]
    )
    assert logged.json["data"]["step_up_expires_at"] is None
    csrf = logged.json["data"]["csrf_token"]
    cookie = next(
        value
        for value in logged.headers.getlist("Set-Cookie")
        if value.startswith("__Host-session=") and "Max-Age=0" not in value
    )
    assert all(flag in cookie for flag in ["Secure", "HttpOnly", "SameSite=Strict", "Path=/"])
    assert "Domain=" not in cookie
    me = client.get(PREFIX + "/auth/me", base_url=ORIGIN)
    assert me.status_code == 200 and me.json["data"]["email"] == "first@example.test"
    validate_response(me, PREFIX + "/auth/me", spec=app.extensions["admin_openapi"])
    assert client.get(PREFIX + "/users", base_url=ORIGIN).status_code == 403
    assert post(client, "/auth/step-up", csrf, {"code": code(secret)}).status_code == 401
    clock[0] += timedelta(seconds=30)
    stepped = post(client, "/auth/step-up", csrf, {"code": code(secret)})
    assert stepped.status_code == 200
    validate_response(
        stepped, PREFIX + "/auth/step-up", method="post", spec=app.extensions["admin_openapi"]
    )
    users = client.get(PREFIX + "/users", base_url=ORIGIN)
    assert users.status_code == 200
    validate_response(users, PREFIX + "/users", spec=app.extensions["admin_openapi"])
    clock[0] += timedelta(minutes=5)
    assert client.get(PREFIX + "/users", base_url=ORIGIN).status_code == 403
    assert post(client, "/auth/logout", csrf, {}).status_code == 200
    assert client.get(PREFIX + "/auth/me", base_url=ORIGIN).status_code == 401
    assert (
        db.session.scalar(
            select(func.count()).select_from(AuditLog).where(AuditLog.action == "login.success")
        )
        == 1
    )


@pytest.mark.parametrize("state", ["unknown", "pending", "disabled", "active"])
def test_login_failures_generic_no_authority_and_durable_count(lifecycle, state):
    user_id, email, _ = active()
    if state != "unknown":
        with db.session.begin():
            db.session.get(AdminUser, user_id).status = state
    else:
        email = "absent@example.test"
    for _ in range(5):
        with pytest.raises(Unauthorized):
            accounts.login(email, "Definitely wrong password", context(), audit())
    assert db.session.scalar(select(func.count()).select_from(AdminSession)) == 0
    db.session.rollback()
    from app.errors import AdminRateLimited

    with pytest.raises(AdminRateLimited):
        security.credential_limits("password", email, ip="192.0.2.9")
    if state != "unknown":
        user = db.session.get(AdminUser, user_id)
        assert user.failed_attempts == 5 and user.locked_until is not None


def test_pending_account_password_never_issues_challenge(lifecycle):
    accounts.bootstrap("pending@example.test", PASSWORD, audit())
    with pytest.raises(Unauthorized):
        accounts.login("pending@example.test", PASSWORD, context(), audit())
    assert (
        db.session.scalar(
            select(func.count())
            .select_from(AdminChallenge)
            .where(AdminChallenge.purpose == "password")
        )
        == 0
    )


def test_invite_enrolment_resend_expiry_revoke_and_secret_redaction(lifecycle, caplog):
    _app, clock = lifecycle
    user_id, _, _ = active()
    _, owner = principal(user_id)
    first = accounts.invite(owner, "invitee@example.test", "viewer", audit()).data
    second = accounts.invite(owner, "invitee@example.test", "editor", audit()).data
    with pytest.raises(Unauthorized):
        accounts.accept_invite(first["token"], PASSWORD, context(), audit())
    enrolled = accounts.accept_invite(second["token"], PASSWORD, context(), audit())
    assert enrolled.preauth.purpose == "invite"
    with pytest.raises(Unauthorized):
        accounts.accept_invite(second["token"], PASSWORD, context(), audit())
    with pytest.raises(Unauthorized):
        accounts.login("invitee@example.test", PASSWORD, context(), audit())
    confirmed = accounts.confirm_enrolment(code(enrolled.data["secret"]), enrolled.preauth, audit())
    assert len(confirmed.data["recovery_codes"]) == 10 and confirmed.session is None
    clock[0] += timedelta(seconds=30)
    pending = accounts.login("invitee@example.test", PASSWORD, context(), audit())
    logged = accounts.complete(code(enrolled.data["secret"]), pending.preauth, audit())
    assert logged.session[1].role == "editor"
    row = db.session.get(AdminInvite, second["id"])
    assert row.token_hash == token_hash(second["token"])
    assert second["token"] not in caplog.text and enrolled.data["secret"] not in caplog.text
    db.session.rollback()
    third = accounts.invite(owner, "expires@example.test", "viewer", audit()).data
    with db.session.begin():
        row = db.session.get(AdminInvite, third["id"])
        row.created_at = sessions.now() - timedelta(days=1)
        row.expires_at = sessions.now()
    with pytest.raises(Unauthorized):
        accounts.accept_invite(third["token"], PASSWORD, context(), audit())
    fourth = accounts.invite(owner, "revoke@example.test", "viewer", audit()).data
    accounts.revoke_invite(owner, fourth["id"], audit())
    with pytest.raises(Unauthorized):
        accounts.accept_invite(fourth["token"], PASSWORD, context(), audit())


def test_recovery_entry_is_restricted_preserves_sole_owner_and_revokes_old_sessions(lifecycle):
    app, clock = lifecycle
    _, old_secret, codes = bootstrap_http(app)
    user_id = db.session.scalar(select(AdminUser.id))
    db.session.rollback()
    reservation, _authority = principal(user_id)
    recovered = accounts.recover("first@example.test", PASSWORD, codes[0], context(), audit())
    assert recovered.session is None and recovered.preauth.purpose == "recovery"
    with pytest.raises(Unauthorized):
        sessions.authenticate(reservation.bearer)
    with pytest.raises(Unauthorized):
        accounts.recover("first@example.test", PASSWORD, codes[0], context(), audit())
    assert db.session.get(AdminUser, user_id).status == "active"
    db.session.rollback()
    with pytest.raises(Unauthorized):
        accounts.complete(code(old_secret), recovered.preauth, audit())
    fresh_codes = accounts.confirm_enrolment(
        code(recovered.data["secret"]), recovered.preauth, audit()
    )
    assert len(fresh_codes.data["recovery_codes"]) == 10
    with pytest.raises(Unauthorized):
        accounts.recover("first@example.test", PASSWORD, codes[1], context(), audit())
    clock[0] += timedelta(seconds=30)
    challenge = accounts.login("first@example.test", PASSWORD, context(), audit())
    with pytest.raises(Unauthorized):
        accounts.complete(code(old_secret), challenge.preauth, audit())
    assert accounts.complete(code(recovered.data["secret"]), challenge.preauth, audit()).session


@pytest.mark.parametrize("changes", [{"role": "viewer"}, {"active": False}, {"reset_factor": True}])
def test_last_usable_owner_cannot_be_removed_even_with_pending_owner(lifecycle, changes):
    user_id, _, _ = active()
    _, owner = principal(user_id)
    with db.session.begin():
        db.session.add(AdminUser(email="pending@example.test", role="owner", status="pending"))
    with pytest.raises(Conflict):
        accounts.manage(owner, user_id, changes, audit())
    assert db.session.get(AdminUser, user_id).status == "active"


@pytest.mark.parametrize("role", ["viewer", "editor"])
def test_nonowners_cannot_manage_or_list_any_accounts(lifecycle, role):
    target, _, _ = active()
    user_id, _, _ = active(role)
    _, actor = principal(user_id)
    with pytest.raises(Forbidden):
        accounts.manage(actor, target, {"active": False}, audit())
    with pytest.raises(Forbidden):
        accounts.invite(actor, "new@example.test", "viewer", audit())
    with pytest.raises(Forbidden):
        accounts.list_accounts(actor, invites=False, limit=20, cursor=None)
    with pytest.raises(Forbidden):
        sessions.list_sessions(actor, target_id=actor.user_id)


def test_password_change_revokes_every_session_and_requires_current_password_and_step_up(lifecycle):
    user_id, email, _ = active("viewer")
    reservation, authority = principal(user_id, fresh=False)
    with pytest.raises(Forbidden):
        accounts.change_password(authority, PASSWORD, "Changed synthetic zebras 42!", audit())
    with db.session.begin():
        db.session.get(AdminSession, authority.handle).step_up_at = sessions.now()
    authority = sessions.authenticate(reservation.bearer)
    with pytest.raises(Unauthorized):
        accounts.change_password(
            authority, "Wrong current password", "Changed synthetic zebras 42!", audit()
        )
    other, _ = principal(user_id)
    changed = accounts.change_password(authority, PASSWORD, "Changed synthetic zebras 42!", audit())
    assert changed.clear
    for bearer in (reservation.bearer, other.bearer):
        with pytest.raises(Unauthorized):
            sessions.authenticate(bearer)
    with pytest.raises(Unauthorized):
        accounts.login(email, PASSWORD, context(), audit())
    assert accounts.login(email, "Changed synthetic zebras 42!", context(), audit()).session is None


def test_owner_reset_requires_reenrolment_and_operator_emergency_preserves_invariant(lifecycle):
    first_id, email, _ = active()
    second_id, _, _ = active()
    _, owner = principal(first_id)
    target_session, _ = principal(second_id)
    reset = accounts.manage(owner, second_id, {"reset_factor": True}, audit())
    with pytest.raises(Unauthorized):
        sessions.authenticate(target_session.bearer)
    target_email = db.session.get(AdminUser, second_id).email
    db.session.rollback()
    with pytest.raises(Unauthorized):
        accounts.login(target_email, PASSWORD, context(), audit())
    db.session.rollback()
    raw = secrets.token_bytes(20)
    accounts.emergency_reset(email, raw, code(raw), audit())
    assert db.session.get(AdminUser, first_id).status == "active"
    db.session.rollback()
    assert len(reset.data["token"]) == 43
    with pytest.raises(Unauthorized):
        accounts.emergency_reset(email, raw, "invalid", audit())


@pytest.mark.parametrize("kind", ["login", "invite", "recovery", "last_owner"])
def test_simultaneous_proof_consumption_and_last_owner_changes_have_one_winner(lifecycle, kind):
    app, _ = lifecycle
    first_id, email, raw = active()
    second_id, _, _ = active()
    _, owner = principal(first_id)
    _, other = principal(second_id)
    if kind == "login":
        restricted = accounts.login(email, PASSWORD, context(), audit()).preauth

        def action(index):
            return accounts.complete(code(raw), restricted, audit())
    elif kind == "invite":
        token = accounts.invite(owner, "race@example.test", "viewer", audit()).data["token"]
        contexts = [context(), context()]

        def action(index):
            return accounts.accept_invite(token, PASSWORD, contexts[index], audit())
    elif kind == "recovery":
        codes = accounts.regenerate_codes(owner, audit()).data["recovery_codes"]
        contexts = [context(), context()]

        def action(index):
            return accounts.recover(email, PASSWORD, codes[0], contexts[index], audit())
    else:

        def action(index):
            actor = [owner, other][index]
            return accounts.manage(actor, actor.user_id, {"role": "viewer"}, audit())

    def worker(index):
        with app.app_context():
            try:
                action(index)
                return "accepted"
            except (Unauthorized, Conflict):
                return "rejected"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(worker, [0, 1]))
    assert sorted(outcomes) == ["accepted", "rejected"]


@pytest.mark.parametrize(
    "point", ["reservation", "context_deletion", "install", "activation", "after_activation"]
)
def test_login_transition_failure_never_reuses_consumed_proof_or_returns_cookie(
    lifecycle, monkeypatch, point
):
    _user_id, email, raw = active()
    restricted = accounts.login(email, PASSWORD, context(), audit()).preauth
    if point == "reservation":

        def fail(*args, **kwargs):
            raise OperationalError("synthetic", {}, Exception())

        monkeypatch.setattr(sessions, "reserve_in_transaction", fail)
    elif point in {"context_deletion", "install"}:
        original_state = admin_store.state

        def fail(family, *args, **kwargs):
            if (
                point == "install" and family == "sessions" and kwargs.get("operation") == "put"
            ) or (
                point == "context_deletion"
                and family == "preauth"
                and kwargs.get("operation") == "delete"
            ):
                raise AdminUnavailable("synthetic")
            return original_state(family, *args, **kwargs)

        monkeypatch.setattr(admin_store, "state", fail)
    elif point == "activation":
        original_record = sessions.record

        def fail(action, *args, **kwargs):
            if action == "login.success":
                raise OperationalError("synthetic", {}, Exception())
            return original_record(action, *args, **kwargs)

        monkeypatch.setattr(sessions, "record", fail)
    else:
        activate = sessions.activate

        def fail(*args, **kwargs):
            activate(*args, **kwargs)
            raise AdminUnavailable("Simulated response lost after activation")

        monkeypatch.setattr(sessions, "activate", fail)
    with pytest.raises(AdminUnavailable):
        accounts.complete(code(raw), restricted, audit())
    row = db.session.scalar(
        select(AdminChallenge).where(AdminChallenge.token_hash == restricted.challenge_hash)
    )
    assert (row.consumed_at is None) == (point == "reservation")
    assert db.session.scalar(
        select(func.count()).select_from(AdminSession).where(AdminSession.state == "active")
    ) == (1 if point == "after_activation" else 0)
    db.session.rollback()
    if point != "reservation":
        with pytest.raises(Unauthorized):
            accounts.complete(code(raw), restricted, audit())


def test_audit_failure_rolls_back_role_and_revocation_and_intents(lifecycle, monkeypatch):
    user_id, _, _ = active()
    target, _, _ = active("viewer")
    _, owner = principal(user_id)
    reservation, _ = principal(target)

    def fail(*args, **kwargs):
        raise OperationalError("synthetic", {}, Exception())

    monkeypatch.setattr(accounts, "register_intent", fail)
    with pytest.raises(AdminUnavailable):
        accounts.manage(owner, target, {"role": "editor"}, audit())
    assert sessions.authenticate(reservation.bearer).role == "viewer"
    assert db.session.scalar(select(func.count()).select_from(NotificationIntent)) == 0


def test_bounded_signed_lists_and_owner_recheck_after_guard(lifecycle):
    owner_id, _, _ = active()
    second_id, _, _ = active()
    _, owner = principal(owner_id)
    _, second = principal(second_id)
    first = accounts.list_accounts(owner, invites=False, limit=1, cursor=None)
    assert len(first["data"]) == 1 and first["meta"]["next_cursor"]
    after = accounts.list_accounts(
        owner, invites=False, limit=1, cursor=first["meta"]["next_cursor"]
    )
    assert after["data"][0]["id"] != first["data"][0]["id"]
    from werkzeug.exceptions import BadRequest

    with pytest.raises(BadRequest):
        accounts.list_accounts(second, invites=False, limit=1, cursor=first["meta"]["next_cursor"])
    accounts.manage(second, owner_id, {"role": "viewer"}, audit())
    with pytest.raises(Unauthorized):
        accounts.invite(owner, "stale@example.test", "owner", audit())


def test_expired_challenge_exhaustion_and_cancellation_cannot_grant_authority(lifecycle):
    _, clock = lifecycle
    _user_id, email, raw = active()
    first = accounts.login(email, PASSWORD, context(), audit()).preauth
    second = accounts.login(email, PASSWORD, context(), audit()).preauth
    with pytest.raises(Unauthorized):
        accounts.complete(code(raw), first, audit())
    clock[0] += timedelta(minutes=5)
    with pytest.raises(Unauthorized):
        accounts.complete(code(raw), second, audit())
    third = accounts.login(email, PASSWORD, context(), audit()).preauth
    accounts.logout(None, third, audit())
    with pytest.raises(Unauthorized):
        accounts.complete(code(raw), third, audit())


def test_cli_bootstrap_hidden_password_and_unsafe_repeat(lifecycle):
    app, _ = lifecycle
    result = app.test_cli_runner().invoke(
        args=["admin", "create", "cli@example.test"], input=PASSWORD + "\n" + PASSWORD + "\n"
    )
    assert result.exit_code == 0, result.output
    assert PASSWORD not in result.output
    assert "One-use enrolment token" in result.output
    repeated = app.test_cli_runner().invoke(
        args=["admin", "create", "other@example.test"], input=PASSWORD + "\n" + PASSWORD + "\n"
    )
    assert repeated.exit_code != 0
    assert db.session.scalar(select(func.count()).select_from(AdminUser)) == 1


@pytest.mark.parametrize(
    "changes",
    [
        {"credential_generation": 9},
        {"role": "owner", "active": True},
        {"active": "true"},
        {"reset_factor": False},
    ],
)
def test_management_mass_assignment_and_non_boolean_inputs_rejected(lifecycle, changes):
    app, _ = lifecycle
    user_id, _, _ = active()
    reservation, owner = principal(user_id)
    client = app.test_client()
    client.set_cookie(sessions.SESSION_COOKIE, reservation.bearer, domain="admin.example.test")
    response = client.patch(
        PREFIX + f"/users/{user_id}",
        base_url=ORIGIN,
        headers={"Origin": ORIGIN, "X-CSRF-Token": owner.csrf},
        json=changes,
    )
    assert response.status_code in {400, 409}


@pytest.mark.parametrize("kind", ["login", "invite", "recovery", "last_owner"])
def test_independent_processes_serialize_account_proofs_and_last_owner(lifecycle, kind):
    import json
    import selectors
    import subprocess
    import sys
    from dataclasses import asdict

    app, _ = lifecycle
    first, email, raw = active()
    second, _, _ = active()
    first_reservation, owner = principal(first)
    second_reservation, _ = principal(second)
    key = app.extensions["admin_credential_keyring"].keys["test"]
    payload = {
        "kind": kind,
        "key": base64.b64encode(key).decode("ascii"),
        "stamp": sessions.now().isoformat(),
        "password": PASSWORD,
        "email": email,
    }
    if kind == "login":
        restricted = accounts.login(email, PASSWORD, context(), audit()).preauth
        payload.update(context=asdict(restricted), code=code(raw))
    elif kind == "invite":
        payload["token"] = accounts.invite(owner, "process@example.test", "viewer", audit()).data[
            "token"
        ]
    elif kind == "recovery":
        payload["code"] = accounts.regenerate_codes(owner, audit()).data["recovery_codes"][0]
    processes = []
    selector = selectors.DefaultSelector()
    try:
        for index in range(2):
            contender = dict(payload)
            if kind in {"invite", "recovery"}:
                contender["context"] = asdict(context())
            if kind == "last_owner":
                contender["bearer"] = [first_reservation.bearer, second_reservation.bearer][index]
            process = subprocess.Popen(
                [sys.executable, "-m", "tests.integration.admin_account_process"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            processes.append(process)
            process.stdin.write(json.dumps(contender) + "\n")
            process.stdin.flush()
            selector.register(process.stdout, selectors.EVENT_READ)
        ready = set()
        while len(ready) < 2:
            events = selector.select(timeout=60)
            assert events, "Account process did not become ready"
            for key, _ in events:
                assert key.fileobj.readline().strip() == "ready"
                ready.add(key.fileobj)
                selector.unregister(key.fileobj)
        for process in processes:
            selector.register(process.stdout, selectors.EVENT_READ)
            process.stdin.write("consume\n")
            process.stdin.flush()
        outcomes = []
        while len(outcomes) < 2:
            events = selector.select(timeout=30)
            assert events, "Account process did not finish"
            for key, _ in events:
                outcomes.append(key.fileobj.readline().strip())
                selector.unregister(key.fileobj)
        assert sorted(outcomes) == ["accepted", "rejected"]
        assert all(process.wait(timeout=10) == 0 for process in processes)
    finally:
        for process in processes:
            if process.poll() is None:
                process.terminate()
            process.communicate(timeout=10)
        selector.close()


def test_pending_factor_migration_roundtrip_keeps_enrolled_accounts(lifecycle):
    from pathlib import Path

    from flask_migrate import downgrade, upgrade
    from sqlalchemy import text

    user_id, email, raw = active()
    challenge = accounts.login(email, PASSWORD, context(), audit()).preauth
    directory = str(Path(__file__).resolve().parents[2] / "migrations")
    try:
        downgrade(directory=directory, revision="c810001")
        assert (
            db.session.scalar(text("SELECT status FROM admin_users WHERE id=:id"), {"id": user_id})
            == "active"
        )
        db.session.remove()
        upgrade(directory=directory)
        assert accounts.complete(code(raw), challenge, audit()).session
    finally:
        db.session.remove()
        upgrade(directory=directory)


@pytest.mark.parametrize(
    "route", ["/auth/login", "/auth/recovery", "/auth/enrolment/start", "/users/invites"]
)
def test_entry_and_management_routes_reject_bad_csrf_before_side_effects(lifecycle, route):
    app, _ = lifecycle
    client = app.test_client()
    client.get(PREFIX + "/auth/csrf", base_url=ORIGIN)
    response = post(client, route, "a" * 43, {})
    assert response.status_code == 403
    assert db.session.scalar(select(func.count()).select_from(AuditLog)) == 0


def test_invite_confirmation_cannot_extend_original_expiry(lifecycle):
    _, clock = lifecycle
    identifier, _, _ = active()
    _, owner = principal(identifier)
    token = accounts.invite(owner, "deadline@example.test", "viewer", audit()).data
    with db.session.begin():
        row = db.session.get(AdminInvite, token["id"])
        row.expires_at = sessions.now() + timedelta(seconds=5)
    setup = accounts.accept_invite(token["token"], PASSWORD, context(), audit())
    clock[0] += timedelta(seconds=5)
    with pytest.raises(Unauthorized):
        accounts.confirm_enrolment(code(setup.data["secret"]), setup.preauth, audit())


def test_credential_generation_revokes_even_if_all_redis_cleanup_fails(lifecycle, monkeypatch):
    user_id, _, _ = active()
    target, _, _ = active("viewer")
    _, owner = principal(user_id)
    reservation, _ = principal(target)
    monkeypatch.setattr(sessions, "_best_effort_delete", lambda *args: None)
    accounts.manage(owner, target, {"active": False}, audit())
    assert sessions.payload(reservation.bearer) is not None
    with pytest.raises(Unauthorized):
        sessions.authenticate(reservation.bearer)


@pytest.mark.parametrize("role", ["viewer", "editor", "owner"])
@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", "/users"),
        ("GET", "/users/invites"),
        ("POST", "/users/invites"),
        ("PATCH", "/users/1"),
        ("DELETE", "/users/invites/1"),
        ("GET", "/users/1/sessions"),
        ("DELETE", "/users/1/sessions/00000000-0000-0000-0000-000000000001"),
    ],
)
def test_real_owner_routes_deny_nonowners_and_missing_step_up(lifecycle, role, method, path):
    app, _ = lifecycle
    identifier, _, _ = active(role)
    reservation, authority = principal(identifier, fresh=role != "owner")
    client = app.test_client()
    client.set_cookie(sessions.SESSION_COOKIE, reservation.bearer, domain="admin.example.test")
    response = client.open(
        PREFIX + path,
        method=method,
        base_url=ORIGIN,
        headers={"Origin": ORIGIN, "X-CSRF-Token": authority.csrf},
        json={} if method != "GET" else None,
    )
    assert response.status_code == 403
    assert response.headers["Cache-Control"] == "no-store"


def test_owner_invitation_and_session_http_contracts(lifecycle):
    app, _ = lifecycle
    identifier, _, _ = active()
    reservation, owner = principal(identifier)
    client = app.test_client()
    client.set_cookie(sessions.SESSION_COOKIE, reservation.bearer, domain="admin.example.test")
    invited = post(
        client, "/users/invites", owner.csrf, {"email": "http@example.test", "role": "viewer"}
    )
    assert invited.status_code == 200, invited.json
    validate_response(
        invited, PREFIX + "/users/invites", method="post", spec=app.extensions["admin_openapi"]
    )
    for path in ["/users/invites", "/auth/sessions", f"/users/{identifier}/sessions"]:
        response = client.get(PREFIX + path, base_url=ORIGIN)
        assert response.status_code == 200, response.json
        contract_path = (
            "/users/{user_id}/sessions" if path == f"/users/{identifier}/sessions" else path
        )
        validate_response(response, PREFIX + contract_path, spec=app.extensions["admin_openapi"])
    invitee = app.test_client()
    csrf = invitee.get(PREFIX + "/auth/csrf", base_url=ORIGIN).json["data"]["csrf_token"]
    accepted = post(
        invitee,
        "/invites/" + invited.json["data"]["token"] + "/accept",
        csrf,
        {"password": PASSWORD},
    )
    assert accepted.status_code == 200, accepted.json
    validate_response(
        accepted,
        PREFIX + "/invites/{token}/accept",
        method="post",
        spec=app.extensions["admin_openapi"],
    )
    assert "__Host-session=" not in str(accepted.headers)


def test_five_factor_failures_exhaust_challenge_and_lock_account(lifecycle):
    user_id, email, _ = active()
    restricted = accounts.login(email, PASSWORD, context(), audit()).preauth
    for _ in range(5):
        with pytest.raises(Unauthorized):
            accounts.complete("invalid", restricted, audit())
    row = db.session.scalar(
        select(AdminChallenge).where(AdminChallenge.token_hash == restricted.challenge_hash)
    )
    assert row.attempts == 5
    user = db.session.get(AdminUser, user_id)
    assert user.failed_attempts == 5 and user.locked_until == sessions.now() + timedelta(minutes=15)


@pytest.mark.parametrize(
    "field,value",
    [
        ("password_hash", ""),
        ("totp_key_id", ""),
        ("totp_ciphertext", b""),
    ],
)
def test_empty_credential_fields_do_not_count_as_another_usable_owner(lifecycle, field, value):
    identifier, _, _ = active()
    other, _, _ = active()
    _, owner = principal(identifier)
    with db.session.begin():
        setattr(db.session.get(AdminUser, other), field, value)
    with pytest.raises(Conflict):
        accounts.manage(owner, identifier, {"role": "viewer"}, audit())


def test_operator_cli_routine_and_sole_owner_emergency_replacement(lifecycle, monkeypatch):
    from app import admin_cli

    app, _ = lifecycle
    identifier, email, _ = active()
    target, target_email, _ = active()
    target_session, _ = principal(target)
    owner_session, _ = principal(identifier)
    runner = app.test_cli_runner()
    reset = runner.invoke(args=["admin", "reset-2fa", target_email])
    assert reset.exit_code == 0 and "One-use enrolment token" in reset.output
    with pytest.raises(Unauthorized):
        sessions.authenticate(target_session.bearer)
    refused = runner.invoke(args=["admin", "reset-2fa", email])
    assert refused.exit_code != 0 and "last usable owner" in refused.output
    replacement = secrets.token_bytes(20)
    original = secrets.token_bytes

    def fixture_bytes(length):
        return replacement if length == 20 else original(length)

    monkeypatch.setattr(admin_cli.secrets, "token_bytes", fixture_bytes)
    proof = code(replacement)
    result = runner.invoke(args=["admin", "reset-2fa", email, "--emergency"], input=proof + "\n")
    assert result.exit_code == 0, result.output
    assert proof not in result.output
    with pytest.raises(Unauthorized):
        sessions.authenticate(owner_session.bearer)
    user = db.session.get(AdminUser, identifier)
    assert user.status == "active"
    assert (
        accounts.accounts._keyring().decrypt(user.id, user.totp_key_id, user.totp_ciphertext)
        == replacement
    )


@pytest.mark.parametrize("purpose", ["password", "bootstrap"])
def test_consumed_restricted_context_is_throttled_before_sql_reads(lifecycle, purpose):
    from sqlalchemy import event

    app, _ = lifecycle
    if purpose == "password":
        _, email, _ = active()
        setup = accounts.login(email, PASSWORD, context(), audit())
        path = "/auth/totp"
    else:
        token = accounts.bootstrap("restricted@example.test", PASSWORD, audit())
        setup = accounts.start_enrolment(token, PASSWORD, context(), audit())
        path = "/auth/enrolment/confirm"
    with db.session.begin():
        row = db.session.scalar(
            select(AdminChallenge).where(AdminChallenge.token_hash == setup.preauth.challenge_hash)
        )
        row.consumed_at = sessions.now()
    client = app.test_client()
    client.set_cookie(sessions.PREAUTH_COOKIE, setup.preauth.bearer, domain="admin.example.test")
    reads = []

    def observe(connection, cursor, statement, parameters, context, executemany):
        if "admin_challenges" in statement:
            reads.append(statement)

    event.listen(db.engine, "before_cursor_execute", observe)
    try:
        for _ in range(5):
            assert post(client, path, setup.preauth.csrf, {"code": "123456"}).status_code == 401
        limited = post(client, path, setup.preauth.csrf, {"code": "123456"})
        assert limited.status_code == 429 and int(limited.headers["Retry-After"]) > 0
        assert len(reads) == 5
    finally:
        event.remove(db.engine, "before_cursor_execute", observe)
