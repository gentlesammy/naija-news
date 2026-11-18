"""Real Redis/SQL session lifecycle, race, crash and revocation proofs."""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import func, select

from app.core import admin_store
from app.core.credentials import token_hash
from app.errors import AdminUnavailable, Forbidden, Unauthorized
from app.extensions import db, redis_client
from app.models.accounts import AdminSession, AdminUser
from app.models.audit import AuditLog
from app.services import sessions
from tests.integration.admin_fixtures import context, issued

pytestmark = pytest.mark.integration


def test_pending_install_activation_and_rotation(admin_state):
    with db.session.begin():
        reserved = sessions.reserve_in_transaction(admin_state["owner"], context())
    with pytest.raises(Unauthorized):
        sessions.authenticate(reserved.bearer)
    principal = sessions.activate(reserved, context())
    assert sessions.authenticate(reserved.bearer).handle == principal.handle
    rotated, current = sessions.rotate(principal, context())
    assert rotated.bearer != reserved.bearer and rotated.csrf != reserved.csrf
    assert current.step_up_at is None
    with pytest.raises(Unauthorized):
        sessions.authenticate(reserved.bearer)
    assert sessions.authenticate(rotated.bearer).handle == rotated.handle
    assert "bearer" not in repr(principal) and reserved.bearer not in repr(reserved)


@pytest.mark.parametrize("boundary", ["idle", "absolute"])
def test_expiry_boundaries_never_extend_absolute_or_resurrect(admin_state, boundary):
    stamp = sessions.now()
    reservation, principal = sessions.issue(admin_state["owner"], context(), stamp=stamp)
    if boundary == "idle":
        assert sessions.authenticate(reservation.bearer, stamp=stamp + timedelta(minutes=29))
        deadline = stamp + timedelta(minutes=59)
    else:
        for minute in range(29, 480, 29):
            assert sessions.authenticate(
                reservation.bearer, stamp=stamp + timedelta(minutes=minute)
            )
        deadline = stamp + timedelta(hours=8)
    with pytest.raises(Unauthorized):
        sessions.authenticate(reservation.bearer, stamp=deadline)
    assert sessions.payload(reservation.bearer, touch=True, stamp=deadline) is None
    assert principal.expires == stamp + timedelta(hours=8)


def test_logout_deletion_touch_race_cannot_resurrect(integration_app, admin_state):
    reservation, principal = issued(admin_state["viewer"])

    def touch(_):
        with integration_app.app_context():
            return sessions.payload(reservation.bearer, touch=True) is not None

    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(touch, i) for i in range(20)]
        sessions.revoke(principal, principal.handle, context())
        [future.result() for future in futures]
    assert sessions.payload(reservation.bearer, touch=True) is None
    with pytest.raises(Unauthorized):
        sessions.authenticate(reservation.bearer)


def test_durable_generation_and_targeted_revocation_survive_redis_delete_failure(
    admin_state, monkeypatch
):
    first, principal = issued(admin_state["viewer"])
    second, _ = issued(admin_state["viewer"])
    monkeypatch.setattr(sessions, "_best_effort_delete", lambda *_args: None)
    sessions.revoke(principal, second.handle, context())
    assert sessions.payload(second.bearer) is not None
    with pytest.raises(Unauthorized):
        sessions.authenticate(second.bearer)
    with db.session.begin():
        sessions.invalidate_all_in_transaction(principal.user_id, context())
    assert sessions.payload(first.bearer) is not None
    with pytest.raises(Unauthorized):
        sessions.authenticate(first.bearer)


def test_corrupt_redis_database_outage_and_audit_failure_fail_closed(admin_state, monkeypatch):
    reservation, principal = issued(admin_state["viewer"])
    with monkeypatch.context() as patch:

        def offline(*_args, **_kwargs):
            raise RedisConnectionError("synthetic outage")

        patch.setattr(redis_client.client, "eval", offline)
        with pytest.raises(AdminUnavailable):
            sessions.authenticate(reservation.bearer)
        with pytest.raises(AdminUnavailable):
            sessions.revoke(principal, principal.handle, context())
    with monkeypatch.context() as patch:

        def broken(*_args, **_kwargs):
            raise RuntimeError("synthetic audit failure")

        patch.setattr(sessions, "record", broken)
        with pytest.raises(RuntimeError):
            sessions.revoke(principal, principal.handle, context())
    assert sessions.authenticate(reservation.bearer)
    redis_client.hset("admin:v1:sessions:data", token_hash(reservation.bearer), "corrupt")
    with pytest.raises(AdminUnavailable):
        sessions.authenticate(reservation.bearer)


def test_pending_failure_and_activation_audit_rollback_mint_no_authority(admin_state, monkeypatch):
    with db.session.begin():
        reservation = sessions.reserve_in_transaction(admin_state["owner"], context())
    with monkeypatch.context() as patch:

        def broken(*_args, **_kwargs):
            raise RuntimeError("audit unavailable")

        patch.setattr(sessions, "record", broken)
        with pytest.raises(RuntimeError):
            sessions.activate(reservation, context())
    assert sessions.payload(reservation.bearer) is None
    assert db.session.get(AdminSession, reservation.handle).state == "pending"
    assert db.session.scalar(select(func.count()).select_from(AuditLog)) == 0
    db.session.rollback()
    with pytest.raises(Unauthorized):
        sessions.activate(reservation, context(), stamp=reservation.created + timedelta(minutes=5))


def test_lockout_committed_after_reservation_prevents_activation(admin_state):
    with db.session.begin():
        reservation = sessions.reserve_in_transaction(admin_state["owner"], context())
    with db.session.begin():
        user = db.session.get(AdminUser, reservation.user_id)
        user.failed_attempts = 5
        user.locked_until = sessions.now() + timedelta(minutes=15)
    with pytest.raises(Unauthorized):
        sessions.activate(reservation, context())
    assert sessions.payload(reservation.bearer) is None
    assert db.session.get(AdminSession, reservation.handle).state == "pending"
    assert db.session.scalar(select(func.count()).select_from(AuditLog)) == 0
    db.session.rollback()


def test_pending_expiry_is_rechecked_after_waiting_for_management_lock(admin_state, monkeypatch):
    with db.session.begin():
        reservation = sessions.reserve_in_transaction(admin_state["owner"], context())
    clock = [reservation.created]
    original = sessions.management_lock

    def delayed_lock():
        original()
        clock[0] += timedelta(minutes=5)

    monkeypatch.setattr(sessions, "now", lambda: clock[0])
    monkeypatch.setattr(sessions, "management_lock", delayed_lock)
    with pytest.raises(Unauthorized):
        sessions.activate(reservation, context())
    assert sessions.payload(reservation.bearer) is None


@pytest.mark.parametrize("delay_at", ["registry", "redis"])
def test_step_up_expiry_is_rechecked_after_dependency_waits(admin_state, monkeypatch, delay_at):
    _, principal = issued(admin_state["owner"])
    stamp = sessions.now()
    with db.session.begin():
        db.session.get(AdminSession, principal.handle).step_up_at = stamp
    clock = [stamp]
    original = sessions._registry

    def delayed_registry(*args, **kwargs):
        result = original(*args, **kwargs)
        clock[0] += timedelta(minutes=5)
        return result

    monkeypatch.setattr(sessions, "now", lambda: clock[0])
    if delay_at == "registry":
        monkeypatch.setattr(sessions, "_registry", delayed_registry)
    else:
        original_state = admin_store.state
        calls = [0]

        def delayed_state(*args, **kwargs):
            result = original_state(*args, **kwargs)
            calls[0] += 1
            if calls[0] == 2:
                clock[0] += timedelta(minutes=5)
            return result

        monkeypatch.setattr(admin_store, "state", delayed_state)
    with pytest.raises(Forbidden), db.session.begin():
        sessions.authorize_in_transaction(principal, step_up=True)


def test_safe_bounded_listing_cross_account_controls_and_step_up(admin_state):
    reservation, viewer = issued(admin_state["viewer"])
    _, owner = issued(admin_state["owner"])
    listing = sessions.list_sessions(viewer)
    assert listing["data"][0]["id"] == reservation.handle
    assert listing["data"][0]["device"] == "Firefox"
    assert reservation.bearer not in json.dumps(listing) and reservation.csrf not in json.dumps(
        listing
    )
    with pytest.raises(Forbidden):
        sessions.list_sessions(viewer, target_id=admin_state["owner"])
    with pytest.raises(Forbidden):
        sessions.revoke(owner, reservation.handle, context(), target_id=viewer.user_id)
    with db.session.begin():
        db.session.get(AdminSession, owner.handle).step_up_at = sessions.now()
    owner = replace(owner, step_up_at=sessions.now())
    sessions.revoke(owner, reservation.handle, context(), target_id=viewer.user_id)
    with pytest.raises(Unauthorized):
        sessions.authenticate(reservation.bearer)


def test_disabled_stale_generation_and_sensitive_write_revalidation(admin_state):
    reservation, principal = issued(admin_state["editor"])
    with db.session.begin():
        user = db.session.get(AdminUser, principal.user_id)
        user.credential_generation += 1
    with pytest.raises(Unauthorized):
        sessions.authenticate(reservation.bearer)
    with pytest.raises(Unauthorized), db.session.begin():
        sessions.authorize_in_transaction(principal)
    with db.session.begin():
        user = db.session.get(AdminUser, principal.user_id)
        user.status = "disabled"
    with pytest.raises(Unauthorized):
        issued(principal.user_id)


def test_two_independent_processes_share_revocation_and_idle_touch(
    integration_app, admin_state, monkeypatch
):
    import selectors
    import subprocess
    import sys

    reservation, principal = issued(admin_state["owner"])
    process = subprocess.Popen(
        [sys.executable, "-m", "tests.integration.admin_session_process"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert process.stdin is not None and process.stdout is not None
    selector = selectors.DefaultSelector()
    selector.register(process.stdout, selectors.EVENT_READ)
    try:
        process.stdin.write(reservation.bearer + "\n")
        process.stdin.flush()
        assert selector.select(timeout=60), "Observer did not authenticate"
        assert process.stdout.readline().strip() == "authenticated"
        monkeypatch.setattr(sessions, "_best_effort_delete", lambda *_args: None)
        sessions.revoke(principal, principal.handle, context())
        assert sessions.payload(reservation.bearer) is not None
        process.stdin.write("recheck\n")
        process.stdin.flush()
        assert selector.select(timeout=30), "Observer did not recheck revocation"
        assert process.stdout.readline().strip() == "revoked"
        assert process.wait(timeout=10) == 0
    finally:
        if process.poll() is None:
            process.terminate()
        process.communicate(timeout=10)
        selector.close()


def test_logout_is_idempotent_and_audited_once(admin_state, monkeypatch):
    reservation, _principal = issued(admin_state["viewer"])
    monkeypatch.setattr(sessions, "_best_effort_delete", lambda *_args: None)
    sessions.logout(reservation.bearer, context())
    sessions.logout(reservation.bearer, context())
    with pytest.raises(Unauthorized):
        sessions.authenticate(reservation.bearer)
    assert (
        db.session.scalar(
            select(func.count()).select_from(AuditLog).where(AuditLog.action == "session.revoked")
        )
        == 1
    )
    db.session.rollback()


def test_rotation_race_has_exactly_one_winner(integration_app, admin_state):
    reservation, principal = issued(admin_state["editor"])

    def rotate(_):
        with integration_app.app_context():
            try:
                sessions.rotate(principal, context())
                return True
            except Unauthorized:
                return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(rotate, range(2))) == [False, True]
    with pytest.raises(Unauthorized):
        sessions.authenticate(reservation.bearer)


def test_sql_failure_never_authenticates_or_reports_logout(admin_state, monkeypatch):
    from sqlalchemy.exc import SQLAlchemyError

    reservation, _ = issued(admin_state["viewer"])
    with monkeypatch.context() as patch:

        def broken(*_args, **_kwargs):
            raise SQLAlchemyError("synthetic dependency failure")

        patch.setattr(db.session, "execute", broken)
        with pytest.raises(AdminUnavailable):
            sessions.authenticate(reservation.bearer)
        with pytest.raises(AdminUnavailable):
            sessions.logout(reservation.bearer, context())
    assert sessions.authenticate(reservation.bearer)


def test_revocation_wins_before_waiting_sensitive_write(integration_app, admin_state):
    from threading import Event

    from app.services import admin_security

    _, principal = issued(admin_state["editor"])
    locked, release = Event(), Event()

    def revoke():
        with integration_app.app_context(), db.session.begin():
            sessions.invalidate_all_in_transaction(principal.user_id, context())
            locked.set()
            assert release.wait(15)

    def write():
        with integration_app.app_context(), pytest.raises(Unauthorized), db.session.begin():
            admin_security.authorize_mutation_in_transaction(principal, "session.revoke_self")
            db.session.get(AdminUser, principal.user_id).last_country = "ZZ"

    with ThreadPoolExecutor(max_workers=2) as pool:
        revoker = pool.submit(revoke)
        try:
            assert locked.wait(15)
            writer = pool.submit(write)
        finally:
            release.set()
        revoker.result(timeout=20)
        writer.result(timeout=20)
    assert db.session.get(AdminUser, principal.user_id).last_country is None
    db.session.rollback()
