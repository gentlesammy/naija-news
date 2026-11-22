"""Factory/method policy, configuration, cookies and cold spec isolation."""

import json
import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from flask import Response
from flask.views import MethodView
from flask_smorest import Blueprint

from app import create_app
from app.config import ConfigError
from app.core.admin_http import private_path, session_cookie
from app.services import admin_security as security


def test_malformed_identity_encoding_is_a_bounded_client_error():
    from werkzeug.exceptions import BadRequest

    with pytest.raises(BadRequest, match="encoding"):
        security.identity("\ud800")


def test_account_management_booleans_keep_explicit_contract_types():
    from marshmallow import ValidationError

    from app.schemas.admin import AdminManageSchema

    schema = AdminManageSchema()
    for value in ["true", "false", 0, 1, None]:
        with pytest.raises(ValidationError):
            schema.load({"active": value})
    assert schema.load({"active": False}) == {"active": False}
    properties = create_app("testing").extensions["admin_openapi"]["components"]["schemas"][
        "AdminManage"
    ]["properties"]
    assert properties["active"]["type"] == "boolean"
    assert properties["reset_factor"]["enum"] == [True]


def test_bootstrap_password_is_not_accepted_in_process_arguments():
    result = (
        create_app("testing")
        .test_cli_runner()
        .invoke(
            args=["admin", "create", "synthetic@example.test", "--password", "not-a-secret-fixture"]
        )
    )
    assert result.exit_code == 2
    assert "No such option" in result.output and "--password" in result.output


@pytest.mark.parametrize(
    "permission,method,step_up",
    [
        (None, "GET", False),
        ("typo", "GET", False),
        ("admin.list", "GET", False),
        ("account.read_self", "POST", False),
        ("auth.password", "GET", False),
    ],
)
def test_factory_refuses_missing_unknown_wrong_method_or_step_up(
    monkeypatch, permission, method, step_up
):
    from app.api.v1 import admin

    blueprint = Blueprint("admin_probe", __name__)

    def probe():
        return {}

    if permission:
        probe = security.requires(permission)(probe)
    if step_up:
        probe = security.requires_step_up(probe)
    blueprint.add_url_rule("/api/v1/admin/probe", view_func=probe, methods=[method])
    monkeypatch.setattr(admin, "BLUEPRINTS", (*admin.BLUEPRINTS, blueprint))
    with pytest.raises(RuntimeError):
        create_app("testing")


def test_factory_checks_each_methodview_and_explicit_options(monkeypatch):
    from app.api.v1 import admin

    class Probe(MethodView):
        @security.requires("account.read_self")
        def get(self):
            return {}

        def post(self):
            return {}

    blueprint = Blueprint("admin_probe", __name__)
    blueprint.add_url_rule("/api/v1/admin/probe", view_func=Probe.as_view("probe"))
    monkeypatch.setattr(admin, "BLUEPRINTS", (*admin.BLUEPRINTS, blueprint))
    with pytest.raises(RuntimeError, match="known"):
        create_app("testing")


@pytest.mark.parametrize("case", ["unguarded_head", "different_head", "explicit_options"])
def test_factory_checks_custom_head_and_refuses_custom_options(monkeypatch, case):
    from app.api.v1 import admin

    class Probe(MethodView):
        @security.requires("account.read_self")
        def get(self):
            return {}

    if case == "unguarded_head":

        def head(self):
            return {}

        Probe.head = head
    elif case == "different_head":

        @security.requires("auth.bootstrap")
        def head(self):
            return {}

        Probe.head = head
    else:

        @security.requires("auth.password")
        def options(self):
            return {}

        Probe.options = options
        Probe.methods = {"GET", "OPTIONS"}
    blueprint = Blueprint("admin_methods_probe", __name__)
    blueprint.add_url_rule("/api/v1/admin/methods", view_func=Probe.as_view("probe"))
    monkeypatch.setattr(admin, "BLUEPRINTS", (*admin.BLUEPRINTS, blueprint))
    with pytest.raises(RuntimeError):
        create_app("testing")


def test_custom_head_with_matching_permission_is_guarded(monkeypatch):
    from app.api.v1 import admin

    class Probe(MethodView):
        @security.requires("account.read_self")
        def get(self):
            return {}

        @security.requires("account.read_self")
        def head(self):
            return {}

    blueprint = Blueprint("admin_methods_probe", __name__)
    blueprint.add_url_rule("/api/v1/admin/methods", view_func=Probe.as_view("probe"))
    monkeypatch.setattr(admin, "BLUEPRINTS", (*admin.BLUEPRINTS, blueprint))
    app = create_app("testing", overrides={"ADMIN_ORIGIN": "https://admin.test"})
    client = app.test_client()
    assert client.get("/api/v1/admin/methods", base_url="https://admin.test").status_code == 401
    response = client.head("/api/v1/admin/methods", base_url="https://admin.test")
    assert response.status_code == 401 and response.data == b""


@pytest.mark.parametrize(
    "path,name", [("/api/v1/admin/probe", "outside"), ("/outside", "admin_probe")]
)
def test_admin_blueprint_namespace_cannot_escape(monkeypatch, path, name):
    from app.api.v1 import admin

    blueprint = Blueprint(name, __name__)

    @security.requires("account.read_self")
    def probe():
        return {}

    blueprint.add_url_rule(path, view_func=probe)
    monkeypatch.setattr(admin, "BLUEPRINTS", (*admin.BLUEPRINTS, blueprint))
    with pytest.raises(RuntimeError, match="namespace"):
        create_app("testing")


@pytest.mark.parametrize(
    "origin",
    [
        "http://admin.test",
        "https://admin.test/",
        "https://user@admin.test",
        "https://admin.test?q=a",
        "null",
        "https://admin.test:bad",
    ],
)
def test_admin_origin_configuration_is_exact_https(origin):
    with pytest.raises(ConfigError):
        create_app("testing", overrides={"ADMIN_ORIGIN": origin})


def test_cookie_attributes_and_original_absolute_deadline():
    stamp = datetime.now(UTC)
    response = Response()
    session_cookie(response, secrets.token_urlsafe(32), stamp + timedelta(seconds=59), stamp=stamp)
    cookie = response.headers["Set-Cookie"]
    assert "__Host-session=" in cookie and "Max-Age=59" in cookie
    assert all(value in cookie for value in ["Secure", "HttpOnly", "SameSite=Strict", "Path=/"])
    assert "Domain=" not in cookie
    with pytest.raises(ValueError):
        session_cookie(response, secrets.token_urlsafe(32), stamp, stamp=stamp)


def test_cold_repeated_factory_exports_are_isolated_and_public_unchanged():
    public = json.loads((Path(__file__).resolve().parents[3] / "docs/openapi/v1.json").read_bytes())
    first = create_app("testing")
    expected = first.extensions["admin_openapi"]
    second = create_app("testing")
    assert second.extensions["admin_openapi"] == expected
    committed = json.loads(
        (Path(__file__).resolve().parents[3] / "docs/openapi/v1-admin.json").read_bytes()
    )
    assert expected == committed
    assert all(path.startswith("/api/v1/admin/") for path in expected["paths"])
    for methods in expected["paths"].values():
        for method, operation in methods.items():
            if method == "parameters":
                continue
            assert operation["x-permission"] in security.KNOWN
            assert operation["x-step-up"] == (operation["x-permission"] in security.STEP_UP)
    for app in (first, second):
        assert app.test_client().get("/api/v1/openapi.json").get_json() == public
        assert all(not path.startswith("/api/v1/admin") for path in public["paths"])
        assert app.test_client().get("/api/v1/admin/openapi.json").status_code != 200


def test_explicit_permission_sets_and_mandatory_step_up():
    assert security.ROLE_PERMISSIONS["viewer"] == security.SELF
    assert security.ROLE_PERMISSIONS["editor"] == security.SELF
    assert security.ROLE_PERMISSIONS["owner"] == security.SELF | security.OWNER
    assert security.OWNER <= security.STEP_UP
    assert "session.revoke_self" not in security.STEP_UP
    assert "account.recovery_codes" in security.STEP_UP


@pytest.mark.parametrize(
    "method,path,status",
    [
        ("GET", "/api/v1/admin/auth/login", 405),
        ("OPTIONS", "/api/v1/admin/auth/missing", 404),
        ("POST", "/api/v1/admin/auth/csrf", 405),
    ],
)
def test_unmatched_admin_methods_preserve_routing_errors_without_dependencies(method, path, status):
    app = create_app("testing")  # No ADMIN_ORIGIN, PostgreSQL or Redis required.
    response = app.test_client().open(path, method=method)
    assert response.status_code == status
    assert response.headers["Cache-Control"] == "no-store"
    assert not any(key.lower().startswith("access-control-") for key, _ in response.headers)


@pytest.mark.parametrize(
    "suffix",
    [
        "secret/accept",
        "malformed/secret/accept",
        "secret/other",
        "\nsecret/accept",
        "\r\nsecret/accept",
    ],
)
def test_invite_path_redaction_includes_malformed_tokens(suffix):
    assert private_path("/api/v1/admin/invites/" + suffix) == "/api/v1/admin/invites/[redacted]"
