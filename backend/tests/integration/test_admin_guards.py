"""Real HTTP role/state matrix, CSRF, abuse limits and spec isolation."""

import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import func, select

from app.errors import AdminRateLimited
from app.extensions import db, redis_client
from app.models.accounts import AdminSession, AdminUser
from app.models.audit import AuditLog
from app.services import admin_security as security
from app.services import sessions
from tests.contracts import validate_response
from tests.integration.admin_fixtures import (
    ORIGIN,
    context,
    issued,
)

pytestmark = pytest.mark.integration
PREFIX = "/api/v1/admin"


def headers(csrf=None, **extra):
    result = {"Origin": ORIGIN, **extra}
    if csrf:
        result["X-CSRF-Token"] = csrf
    return result


@pytest.mark.parametrize(
    "state",
    [
        "anonymous",
        "preauth",
        "password",
        "viewer",
        "editor",
        "owner",
        "fresh_owner",
        "expired_owner",
        "disabled",
        "stale",
    ],
)
@pytest.mark.parametrize(
    "operation,method",
    [("read", "GET"), ("self", "POST"), ("owner_read", "GET"), ("owner_write", "PATCH")],
)
def test_route_role_state_matrix(
    integration_app, admin_state, guarded_routes, state, operation, method
):
    csrf = None
    client = guarded_routes
    if state in {"preauth", "password"}:
        with integration_app.test_request_context():
            restricted = security.create_preauth(
                purpose="password" if state == "password" else "preauth",
                challenge_hash="a" * 64 if state == "password" else None,
            )
        client.set_cookie(sessions.PREAUTH_COOKIE, restricted.bearer, domain="admin.example.test")
        csrf = restricted.csrf
    elif state != "anonymous":
        role = state if state in {"viewer", "editor", "owner"} else "owner"
        reservation, principal = issued(admin_state[role])
        csrf = reservation.csrf
        client.set_cookie(sessions.SESSION_COOKIE, reservation.bearer, domain="admin.example.test")
        if state in {"fresh_owner", "expired_owner", "disabled", "stale"}:
            with db.session.begin():
                if state in {"fresh_owner", "expired_owner"}:
                    db.session.get(AdminSession, principal.handle).step_up_at = (
                        sessions.now() - timedelta(seconds=60 if state == "fresh_owner" else 300)
                    )
                elif state == "disabled":
                    db.session.get(AdminUser, principal.user_id).status = "disabled"
                else:
                    db.session.get(AdminUser, principal.user_id).credential_generation += 1
    response = client.open(
        PREFIX + "/probe/" + operation,
        method=method,
        base_url=ORIGIN,
        headers=headers(csrf),
        json={} if method != "GET" else None,
    )
    if state in {"anonymous", "preauth", "password", "disabled", "stale"}:
        expected = 403 if state == "anonymous" and method != "GET" else 401
    elif operation.startswith("owner"):
        expected = 200 if state == "fresh_owner" else 403
    else:
        expected = 200
    assert response.status_code == expected
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert not any(key.lower().startswith("access-control-") for key, _value in response.headers)


def test_bootstrap_cookie_csrf_absolute_expiry_and_head_no_allocation(
    integration_app, admin_state, guarded_routes, monkeypatch
):
    client = guarded_routes
    empty_head = client.head(PREFIX + "/auth/csrf", base_url=ORIGIN)
    assert (
        empty_head.status_code == 200
        and not empty_head.data
        and "Set-Cookie" not in empty_head.headers
    )
    assert redis_client.hlen("admin:v1:preauth:data") == 0
    stamp = sessions.now()
    monkeypatch.setattr(sessions, "now", lambda: stamp)
    response = client.get(PREFIX + "/auth/csrf", base_url=ORIGIN)
    validate_response(
        response, PREFIX + "/auth/csrf", spec=integration_app.extensions["admin_openapi"]
    )
    token = response.json["data"]["csrf_token"]
    cookie = response.headers["Set-Cookie"]
    assert all(
        item in cookie
        for item in [
            "__Host-admin-preauth=",
            "Secure",
            "HttpOnly",
            "SameSite=Strict",
            "Path=/",
            "Max-Age=600",
        ]
    )
    assert "Domain=" not in cookie
    assert client.head(PREFIX + "/auth/csrf", base_url=ORIGIN).status_code == 200
    assert redis_client.hlen("admin:v1:preauth:data") == 1
    monkeypatch.setattr(sessions, "now", lambda: stamp + timedelta(minutes=9))
    again = client.get(PREFIX + "/auth/csrf", base_url=ORIGIN)
    assert again.json["data"]["csrf_token"] == token and "Set-Cookie" not in again.headers
    monkeypatch.setattr(sessions, "now", lambda: stamp + timedelta(minutes=10))
    replaced = client.get(PREFIX + "/auth/csrf", base_url=ORIGIN)
    assert replaced.json["data"]["csrf_token"] != token


@pytest.mark.parametrize(
    "origin", [None, "null", "https://evil.test", ORIGIN + "/", ORIGIN + ",https://evil.test"]
)
def test_mutation_bad_origin_or_csrf_has_no_handler_side_effect(
    admin_state, guarded_routes, origin
):
    reservation, principal = issued(admin_state["viewer"])
    guarded_routes.set_cookie(
        sessions.SESSION_COOKIE, reservation.bearer, domain="admin.example.test"
    )
    request_headers = {"X-CSRF-Token": reservation.csrf}
    if origin is not None:
        request_headers["Origin"] = origin
    response = guarded_routes.post(
        PREFIX + "/probe/self", base_url=ORIGIN, headers=request_headers, json={}
    )
    assert response.status_code == 403
    assert db.session.get(AdminSession, principal.handle).state == "active"
    db.session.rollback()


@pytest.mark.parametrize("token", [None, "bad", "a" * 43, "\u00e9" * 43])
def test_exact_csrf_required_even_for_viewer_self_service(admin_state, guarded_routes, token):
    reservation, _ = issued(admin_state["viewer"])
    guarded_routes.set_cookie(
        sessions.SESSION_COOKIE, reservation.bearer, domain="admin.example.test"
    )
    assert (
        guarded_routes.post(
            PREFIX + "/probe/self", base_url=ORIGIN, headers=headers(token), json={}
        ).status_code
        == 403
    )


def test_prelogin_csrf_and_wrong_purpose_context_are_enforced(admin_state, guarded_routes):
    token = guarded_routes.get(PREFIX + "/auth/csrf", base_url=ORIGIN).json["data"]["csrf_token"]
    assert (
        guarded_routes.post(
            PREFIX + "/probe/password", base_url=ORIGIN, headers=headers(), json={}
        ).status_code
        == 403
    )
    assert (
        guarded_routes.post(
            PREFIX + "/probe/password",
            base_url=ORIGIN,
            headers=headers(token),
            json={"email": "absent@example.test"},
        ).status_code
        == 200
    )
    assert (
        guarded_routes.post(
            PREFIX + "/probe/complete", base_url=ORIGIN, headers=headers(token), json={}
        ).status_code
        == 401
    )
    assert (
        guarded_routes.post(
            PREFIX + "/probe/enrol", base_url=ORIGIN, headers=headers(token), json={}
        ).status_code
        == 401
    )


def test_admin_cors_conditionals_methods_content_type_and_redacted_errors(
    admin_state, guarded_routes, caplog
):
    reservation, _ = issued(admin_state["owner"])
    guarded_routes.set_cookie(
        sessions.SESSION_COOKIE, reservation.bearer, domain="admin.example.test"
    )
    assert (
        guarded_routes.get(
            PREFIX + "/probe/read", base_url=ORIGIN, headers={"Sec-Fetch-Site": "cross-site"}
        ).status_code
        == 403
    )
    read = guarded_routes.get(
        PREFIX + "/probe/read", base_url=ORIGIN, headers={"If-None-Match": "*"}
    )
    assert read.status_code == 200 and "ETag" not in read.headers
    head = guarded_routes.head(PREFIX + "/probe/read", base_url=ORIGIN)
    assert head.status_code == 200 and not head.data
    options = guarded_routes.options(
        PREFIX + "/probe/self",
        base_url=ORIGIN,
        headers=headers(**{"Access-Control-Request-Method": "POST"}),
    )
    assert options.status_code == 200 and not options.data
    assert not any(k.lower().startswith("access-control-") for k, _value in options.headers)
    assert (
        guarded_routes.put(
            PREFIX + "/probe/read", base_url=ORIGIN, headers=headers(reservation.csrf), json={}
        ).status_code
        == 405
    )
    assert (
        guarded_routes.post(
            PREFIX + "/probe/self", base_url=ORIGIN, headers=headers(reservation.csrf), data="{}"
        ).status_code
        == 415
    )
    secret = secrets.token_urlsafe(32)
    missing = guarded_routes.post(
        PREFIX + "/invites/" + secret + "/accept",
        base_url=ORIGIN,
        headers=headers(reservation.csrf),
        json={},
    )
    assert missing.status_code == 404 and secret not in missing.get_data(as_text=True)
    assert secret not in caplog.text


def test_runtime_admin_spec_is_owner_step_up_only(integration_app, admin_state):
    from app import create_app
    from tests.integration.conftest import IsolatedHTTPClient

    owner_reservation, owner = issued(admin_state["owner"])
    viewer_reservation, _ = issued(admin_state["viewer"])
    app = create_app("testing", overrides={"ADMIN_DOCS_ENABLED": True, "ADMIN_ORIGIN": ORIGIN})
    app.test_client_class = IsolatedHTTPClient
    client = app.test_client()
    assert client.get(PREFIX + "/openapi.json", base_url=ORIGIN).status_code == 401
    client.set_cookie(
        sessions.SESSION_COOKIE, viewer_reservation.bearer, domain="admin.example.test"
    )
    assert client.get(PREFIX + "/openapi.json", base_url=ORIGIN).status_code == 403
    client.set_cookie(
        sessions.SESSION_COOKIE, owner_reservation.bearer, domain="admin.example.test"
    )
    assert client.get(PREFIX + "/openapi.json", base_url=ORIGIN).status_code == 403
    with db.session.begin():
        db.session.get(AdminSession, owner.handle).step_up_at = sessions.now()
    response = client.get(PREFIX + "/openapi.json", base_url=ORIGIN)
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    assert all(path.startswith(PREFIX + "/") for path in response.json["paths"])
    assert not any(
        path.startswith(PREFIX + "/")
        for path in client.get("/api/v1/openapi.json", base_url=ORIGIN).json["paths"]
    )


def test_read_step_up_checks_time_after_slow_authentication(
    admin_state, guarded_routes, monkeypatch
):
    reservation, principal = issued(admin_state["owner"])
    guarded_routes.set_cookie(
        sessions.SESSION_COOKIE, reservation.bearer, domain="admin.example.test"
    )
    stamp = sessions.now()
    with db.session.begin():
        db.session.get(AdminSession, principal.handle).step_up_at = stamp
    clock = [stamp]
    original = sessions.authenticate

    def delayed(*args, **kwargs):
        result = original(*args, **kwargs)
        clock[0] += timedelta(minutes=5)
        return result

    monkeypatch.setattr(sessions, "now", lambda: clock[0])
    monkeypatch.setattr(sessions, "authenticate", delayed)
    assert guarded_routes.get(PREFIX + "/probe/owner_read", base_url=ORIGIN).status_code == 403


def test_real_redis_quotas_shared_per_account_ip_and_mutation(
    admin_state, integration_app, guarded_routes, monkeypatch
):
    stamp = sessions.now().replace(second=1, microsecond=0)
    monkeypatch.setattr(sessions, "now", lambda: stamp)
    for _ in range(5):
        security.credential_limits("password", "absent@example.test", ip="192.0.2.1", stamp=stamp)
    with pytest.raises(AdminRateLimited) as limited:
        security.credential_limits("password", "absent@example.test", ip="192.0.2.2", stamp=stamp)
    assert limited.value.retry_after == 59
    security.credential_limits(
        "password", "absent@example.test", ip="192.0.2.1", stamp=stamp + timedelta(seconds=59)
    )
    reservation, _ = issued(admin_state["viewer"])
    guarded_routes.set_cookie(
        sessions.SESSION_COOKIE, reservation.bearer, domain="admin.example.test"
    )
    for _ in range(60):
        assert (
            guarded_routes.post(
                PREFIX + "/probe/self", base_url=ORIGIN, headers=headers(reservation.csrf), json={}
            ).status_code
            == 200
        )
    assert (
        guarded_routes.post(
            PREFIX + "/probe/self", base_url=ORIGIN, headers=headers(reservation.csrf), json={}
        ).status_code
        == 429
    )


def test_atomic_lockout_shadow_equivalence_redis_loss_and_expiry(integration_app, admin_state):
    stamp = sessions.now()

    def fail(_):
        with integration_app.app_context():
            security.record_failure("viewer@example.test", context(), stamp=stamp)

    with ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(fail, range(5)))
    user = db.session.get(AdminUser, admin_state["viewer"])
    assert user.failed_attempts == 5 and user.locked_until == stamp + timedelta(minutes=15)
    assert (
        db.session.scalar(
            select(func.count()).select_from(AuditLog).where(AuditLog.action == "account.locked")
        )
        == 1
    )
    db.session.rollback()
    for _ in range(5):
        security.record_failure("shadow@example.test", context(), stamp=stamp)
    for email in ["viewer@example.test", "shadow@example.test"]:
        with pytest.raises(AdminRateLimited) as blocked:
            security.credential_limits("password", email, ip="192.0.2.1", stamp=stamp)
        assert blocked.value.retry_after == 900
    # Loss of shadow/ephemeral state cannot clear the real SQL lockout.
    redis_client.delete("admin:v1:failures:data", "admin:v1:failures:expiry")
    with pytest.raises(AdminRateLimited):
        security.credential_limits("password", "viewer@example.test", ip="192.0.2.1", stamp=stamp)
    security.record_failure("viewer@example.test", context(), stamp=stamp + timedelta(minutes=15))
    user = db.session.get(AdminUser, admin_state["viewer"])
    assert user.failed_attempts == 1 and user.locked_until is None
    db.session.rollback()


def test_bounded_namespaces_and_outage_fail_closed(admin_state, guarded_routes, monkeypatch):
    sessions.milliseconds(sessions.now())
    redis_client.hset("admin:v1:preauth:data", mapping={str(i): "reserved" for i in range(4096)})
    response = guarded_routes.get(PREFIX + "/auth/csrf", base_url=ORIGIN)
    assert response.status_code == 503 and response.headers["Retry-After"] == "5"
    assert redis_client.hlen("admin:v1:preauth:data") == 4096
    redis_client.delete("admin:v1:preauth:data", "admin:v1:preauth:expiry")

    def offline(*_args, **_kwargs):
        raise RedisConnectionError("synthetic")

    monkeypatch.setattr(redis_client.client, "eval", offline)
    response = guarded_routes.get(PREFIX + "/auth/csrf", base_url=ORIGIN)
    assert response.status_code == 503 and "Set-Cookie" not in response.headers


def test_trusted_ip_requires_explicit_peer_and_unambiguous_dedicated_header(
    integration_app, admin_state
):
    with integration_app.test_request_context(
        headers={"X-Forwarded-For": "203.0.113.1", "X-Admin-Client-IP": "203.0.113.2"},
        environ_base={"REMOTE_ADDR": "192.0.2.1"},
    ):
        assert security.trusted_ip() == "192.0.2.1"
    integration_app.config["ADMIN_TRUSTED_INGRESS_PEERS"] = ("192.0.2.1",)
    with integration_app.test_request_context(
        headers={"X-Admin-Client-IP": "203.0.113.2"}, environ_base={"REMOTE_ADDR": "192.0.2.1"}
    ):
        assert security.trusted_ip() == "203.0.113.2"
    from app.errors import Forbidden

    with (
        integration_app.test_request_context(
            headers={"X-Admin-Client-IP": "203.0.113.2, 203.0.113.3"},
            environ_base={"REMOTE_ADDR": "192.0.2.1"},
        ),
        pytest.raises(Forbidden),
    ):
        security.trusted_ip()
