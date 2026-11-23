"""Live route, state, CSRF and logical audit evidence on disposable services."""

import hashlib
import json
import re
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app import create_app
from app.extensions import db
from app.models.accounts import AdminChallenge, AdminSession, AdminUser
from app.models.audit import AuditLog
from app.services import admin_accounts as accounts
from app.services import sessions
from tests.contracts import validate_response
from tests.integration.admin_fixtures import ORIGIN
from tests.integration.test_admin_accounts import (
    PASSWORD,
    active,
    audit,
    code,
    context,
    principal,
)
from tests.integration.test_admin_accounts import lifecycle as lifecycle
from tests.phase8a_requirements import AUDIT_VARIANTS, MUTATIONS, ROUTES, STATES

pytestmark = pytest.mark.integration
PREFIX = "/api/v1/admin"
HOST = "admin.example.test"
ROUTE_BY_NAME = {route.name: route for route in ROUTES}
SAMPLE = {
    "handle": "00000000-0000-0000-0000-000000000001",
    "invite_id": 1,
    "user_id": 1,
    "token": "A" * 43,
}
SIGNED_IN = {state for state in STATES if state.startswith(("viewer", "editor", "owner-"))}
FRESH = {"viewer", "editor", "owner-fresh"}
VARIANT_ROUTES = {
    "disable": "manage",
    "enable": "manage",
    "reset": "manage",
    "cancel": "logout",
    "confirm-recovery": "enrol-confirm",
}


@pytest.fixture
def committed_spec():
    path = Path(__file__).resolve().parents[3] / "docs/openapi/v1-admin.json"
    return json.loads(path.read_text(encoding="utf-8"))


def docs_app(base):
    app = create_app("testing", overrides={"ADMIN_ORIGIN": ORIGIN, "ADMIN_DOCS_ENABLED": True})
    app.test_client_class = base.test_client_class
    app.extensions["admin_credential_keyring"] = base.extensions["admin_credential_keyring"]
    return app


def test_admin_route_inventory(lifecycle, committed_spec):
    base, _ = lifecycle
    app = docs_app(base)
    expected = {(PREFIX + route.path, route.method) for route in ROUTES}
    registered = set()
    for rule in app.url_map.iter_rules():
        if rule.rule.startswith(PREFIX + "/"):
            path = re.sub(r"<(?:[^:>]+:)?([^>]+)>", r"{\1}", rule.rule)
            methods = rule.methods or set()
            assert rule.provide_automatic_options and "OPTIONS" in methods
            assert ("HEAD" in methods) == ("GET" in methods)
            registered.update((path, method) for method in methods - {"HEAD", "OPTIONS"})
    assert registered == expected
    declared = {
        (path, method.upper())
        for path, operations in committed_spec["paths"].items()
        for method in operations
        if method != "parameters"
    }
    assert declared == expected - {(PREFIX + "/openapi.json", "GET")}
    assert base.extensions["admin_openapi"] == committed_spec
    runtime = app.extensions["admin_openapi"]
    assert {
        path: value for path, value in runtime["paths"].items() if path != PREFIX + "/openapi.json"
    } == committed_spec["paths"]
    assert all(rule.rule != PREFIX + "/openapi.json" for rule in base.url_map.iter_rules())


def attach_preauth(client, state):
    client.set_cookie(sessions.PREAUTH_COOKIE, state.bearer, domain=HOST)
    return state.csrf


def attach_session(client, reservation, authority):
    client.set_cookie(sessions.SESSION_COOKIE, reservation.bearer, domain=HOST)
    return authority.csrf


def bootstrap_setup():
    token = accounts.bootstrap("bootstrap@example.test", PASSWORD, audit())
    return accounts.start_enrolment(token, PASSWORD, context(), audit())


def recovery_setup(user_id, email):
    proofs = accounts.accounts.regenerate_recovery_codes(user_id, audit())
    return accounts.recover(email, PASSWORD, proofs[0], context(), audit())


def matrix_client(app, state):
    client = app.test_client()
    if state == "anonymous":
        return client, None
    if state == "setup":
        return client, attach_preauth(client, bootstrap_setup().preauth)
    if state == "preauth":
        return client, attach_preauth(client, context())
    if state == "password":
        _, email, _ = active("viewer")
        transition = accounts.login(email, PASSWORD, context(), audit())
        return client, attach_preauth(client, transition.preauth)
    role = state.split("-")[0] if state.startswith(("viewer", "editor")) else "owner"
    owner, _, _ = active(role)
    expired = state.endswith("-expired")
    reservation, authority = principal(owner, fresh=state in FRESH or expired)
    if expired or state in {"stale", "disabled"}:
        with db.session.begin():
            if expired:
                record = db.session.get(AdminSession, authority.handle)
                record.step_up_at = sessions.now() - timedelta(minutes=5)
            else:
                user = db.session.get(AdminUser, owner)
                if state == "stale":
                    user.credential_generation += 1
                else:
                    user.status = "disabled"
    return client, attach_session(client, reservation, authority)


def expected_status(route, state):
    if route.authority == "bootstrap":
        return 200
    if state == "anonymous" and route.audit:
        return 403
    if route.authority == "logout":
        return 400
    if state in {"stale", "disabled"}:
        return 401
    allowed = {
        "entry": {"preauth"},
        "password": {"password"},
        "setup": {"setup"},
        "self": SIGNED_IN,
        "self-step": FRESH,
        "owner": {"owner-fresh"},
    }[route.authority]
    if state in allowed:
        return 400 if route.audit else 200
    if state in SIGNED_IN and route.authority in {"owner", "self-step"}:
        return 403
    return 401


def check_privacy(response):
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "noindex" in response.headers["X-Robots-Tag"]
    assert all(not name.lower().startswith("access-control-") for name, _ in response.headers)
    assert {"ETag", "Age", "Expires", "Last-Modified"}.isdisjoint(response.headers.keys())


@pytest.mark.parametrize("state", STATES)
def test_admin_route_matrix(lifecycle, committed_spec, state):
    base, _ = lifecycle
    app = docs_app(base)
    client, csrf = matrix_client(app, state)
    request_headers = {"Origin": ORIGIN}
    if csrf:
        request_headers["X-CSRF-Token"] = csrf
    for route in ROUTES:
        method, path = route.method, PREFIX + route.path.format(**SAMPLE)
        # Isolate cookies across operations, including the bootstrap that can allocate one.
        test_client, token = app.test_client(), None
        for name in (sessions.PREAUTH_COOKIE, sessions.SESSION_COOKIE):
            cookie = client.get_cookie(name, domain=HOST)
            if cookie:
                test_client.set_cookie(name, cookie.value, domain=HOST)
                token = csrf
        headers = {"Origin": ORIGIN, **({"X-CSRF-Token": token} if token else {})}
        response = test_client.open(
            path,
            method=method,
            base_url=ORIGIN,
            headers=headers,
            json={"unexpected": True} if route.audit else None,
        )
        expected = expected_status(route, state)
        assert response.status_code == expected, (route.name, state, method, response.status_code)
        check_privacy(response)
        if route.name == "runtime-spec":
            if expected == 200:
                assert response.json == app.extensions["admin_openapi"]
        else:
            validate_response(
                response, PREFIX + route.path, spec=committed_spec, method=method.lower()
            )
        if method == "GET":
            head = test_client.head(path, base_url=ORIGIN, headers=request_headers)
            assert head.status_code == expected and head.data == b"", (route.name, state)
            check_privacy(head)
        options = test_client.options(path, base_url=ORIGIN, headers=request_headers)
        assert options.status_code == 200 and method in options.allow
        check_privacy(options)


def prepare_write(app, name):
    route = ROUTE_BY_NAME[VARIANT_ROUTES.get(name, name)]
    client = app.test_client()
    params = dict(SAMPLE)
    body = {}
    if name == "enrol-start":
        setup = accounts.bootstrap("bootstrap@example.test", PASSWORD, audit())
        return (
            route,
            client,
            params,
            attach_preauth(client, context()),
            {
                "token": setup,
                "password": PASSWORD,
            },
        )
    if name in {"enrol-confirm", "cancel"}:
        setup = bootstrap_setup()
        body = {"code": code(setup.data["secret"])} if name == "enrol-confirm" else {}
        return route, client, params, attach_preauth(client, setup.preauth), body
    user, email, secret = active()
    if name == "login":
        body = {"email": email, "password": PASSWORD}
        return route, client, params, attach_preauth(client, context()), body
    if name == "totp":
        stage = accounts.login(email, PASSWORD, context(), audit())
        return route, client, params, attach_preauth(client, stage.preauth), {"code": code(secret)}
    if name == "recover":
        proof = accounts.accounts.regenerate_recovery_codes(user, audit())[0]
        body = {"email": email, "password": PASSWORD, "code": proof}
        return route, client, params, attach_preauth(client, context()), body
    if name == "confirm-recovery":
        setup = recovery_setup(user, email)
        body = {"code": code(setup.data["secret"])}
        return route, client, params, attach_preauth(client, setup.preauth), body
    reservation, authority = principal(user)
    if name in {"accept", "revoke-invite"}:
        invite = accounts.invite(authority, "invitee@example.test", "viewer", audit()).data
        if name == "accept":
            params["token"] = invite["token"]
            body = {"password": PASSWORD}
            return route, client, params, attach_preauth(client, context()), body
        params["invite_id"] = invite["id"]
    elif name == "invite":
        body = {"email": "invitee@example.test", "role": "editor"}
    elif name in {"manage", "enable", "disable", "reset", "revoke-user"}:
        target, _, _ = active("viewer")
        params["user_id"] = target
        if name == "enable":
            with db.session.begin():
                db.session.get(AdminUser, target).status = "disabled"
        if name == "revoke-user":
            _, other = principal(target, fresh=False)
            params["handle"] = other.handle
        body = {
            "manage": {"role": "editor"},
            "enable": {"active": True},
            "disable": {"active": False},
            "reset": {"reset_factor": True},
            "revoke-user": {},
        }[name]
    elif name == "revoke-self":
        _, other = principal(user, fresh=False)
        params["handle"] = other.handle
    elif name == "password":
        body = {"current_password": PASSWORD, "password": PASSWORD + " updated"}
    elif name == "step-up":
        body = {"code": code(secret)}
    return route, client, params, attach_session(client, reservation, authority), body


def send(prepared, request_id, csrf):
    route, client, params, _, body = prepared
    headers = {"Origin": ORIGIN, "X-Request-ID": request_id}
    if csrf is not None:
        headers["X-CSRF-Token"] = csrf
    return client.open(
        PREFIX + route.path.format(**params),
        method=route.method,
        base_url=ORIGIN,
        headers=headers,
        json=body,
    )


def request_audits(identifier):
    correlation = hashlib.sha256(identifier.encode()).hexdigest()
    with db.session.begin():
        return db.session.execute(
            select(AuditLog.action, AuditLog.before, AuditLog.after).where(
                AuditLog.request_id == correlation
            )
        ).all()


@pytest.mark.parametrize("name", [route.name for route in MUTATIONS])
def test_admin_mutation_csrf(lifecycle, committed_spec, name):
    app, _ = lifecycle
    prepared = prepare_write(app, name)
    route = prepared[0]
    for invalid in (None, "x" * 43):
        identifier = uuid4().hex
        response = send(prepared, identifier, invalid)
        assert response.status_code == 403
        assert response.json["detail"] == "CSRF verification required."
        check_privacy(response)
        validate_response(
            response, PREFIX + route.path, spec=committed_spec, method=route.method.lower()
        )
        correlation = response.headers["X-Request-ID"]
        assert correlation != identifier and request_audits(correlation) == []


@pytest.mark.parametrize("name", [*(route.name for route in MUTATIONS), *AUDIT_VARIANTS])
def test_admin_mutation_audit(lifecycle, committed_spec, name):
    app, _ = lifecycle
    prepared = prepare_write(app, name)
    route = prepared[0]
    identifier = uuid4().hex
    response = send(prepared, identifier, prepared[3])
    assert response.status_code == 200, (name, response.status_code)
    validate_response(
        response, PREFIX + route.path, spec=committed_spec, method=route.method.lower()
    )
    check_privacy(response)
    correlation = response.headers["X-Request-ID"]
    assert correlation != identifier
    rows = request_audits(correlation)
    actions = [row.action for row in rows]
    assert actions.count(AUDIT_VARIANTS.get(name, route.audit)) == 1
    assert len(actions) == len(set(actions))
    for row in rows:
        assert (
            not {"password", "code", "token", "secret", "csrf_token"}
            & (row.before | row.after).keys()
        )


@pytest.mark.parametrize("name", ["login", "enrol-start", "cancel"])
def test_admin_challenge_audit_rollback(lifecycle, monkeypatch, name):
    app, _ = lifecycle
    prepared = prepare_write(app, name)

    def challenge_state():
        with db.session.begin():
            return db.session.execute(
                select(
                    AdminChallenge.id,
                    AdminChallenge.consumed_at,
                    AdminChallenge.pending_totp_key_id,
                ).order_by(AdminChallenge.id)
            ).all()

    before = challenge_state()

    def unavailable(*args, **kwargs):
        raise OperationalError("Synthetic audit failure", {}, RuntimeError("unavailable"))

    monkeypatch.setattr(accounts, "record", unavailable)
    identifier = uuid4().hex
    response = send(prepared, identifier, prepared[3])
    assert response.status_code == 503 and "Set-Cookie" not in response.headers
    assert request_audits(response.headers["X-Request-ID"]) == [] and challenge_state() == before
