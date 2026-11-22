"""Flask extension instances.

Each extension is created once here, unbound, and attached to the app in
``create_app()`` via ``init_extensions()``. Import these objects anywhere; never
instantiate a second copy.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from copy import deepcopy
from typing import Any, cast
from weakref import finalize

from celery import Celery, Task
from flask import Flask, Response, current_app, jsonify, request
from flask_cors import CORS
from flask_limiter import ApplicationLimit, Limiter
from flask_migrate import Migrate
from flask_smorest import Api
from flask_sqlalchemy import SQLAlchemy
from redis import Redis
from sqlalchemy import MetaData

# Deterministic constraint names so Alembic autogenerate produces stable,
# reviewable migrations (and downgrades can drop constraints by name).
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class NaijaNewsApi(Api):
    """Flask-Smorest Api whose documented error body matches our problem+json format."""

    DEFAULT_ERROR_RESPONSE_NAME = "DEFAULT_PROBLEM"
    # Flask-Smorest creates these dynamically; the plugins have no typed stubs.
    spec: Any
    flask_plugin: Any
    ma_plugin: Any

    def _openapi_json(self) -> Response:
        # The extension is shared; immutable exports belong to each factory app.
        return jsonify(current_app.extensions["public_openapi"])

    def register_admin_contracts(
        self,
        app: Flask,
        blueprints: Iterable[Any],
        problem_schema: Any,
        docs_blueprint: Any | None = None,
    ) -> None:
        """Separate APISpec plugin state, NOT a competing Flask API extension."""
        public = (self.spec, self.flask_plugin, self.ma_plugin)
        app.extensions["public_openapi"] = deepcopy(self.spec.to_dict())
        try:
            self._init_spec()
            self.spec.components.response(
                "DEFAULT_PROBLEM",
                {
                    "description": "Redacted problem details",
                    "content": {"application/problem+json": {"schema": problem_schema}},
                },
            )
            self.spec.components.security_scheme(
                "AdminSession",
                {
                    "type": "apiKey",
                    "in": "cookie",
                    "name": "__Host-session",
                    "description": (
                        "Opaque Secure/HttpOnly/Strict cookie; "
                        "current SQL and Redis authority required."
                    ),
                },
            )
            self.spec.components.security_scheme(
                "AdminCsrf",
                {
                    "type": "apiKey",
                    "in": "header",
                    "name": "X-CSRF-Token",
                    "description": (
                        "Session/pre-auth synchronizer token and exact Origin on mutations."
                    ),
                },
            )
            self.spec.components.security_scheme(
                "AdminPreauth",
                {
                    "type": "apiKey",
                    "in": "cookie",
                    "name": "__Host-admin-preauth",
                    "description": "Bounded restricted context; never an authenticated session.",
                },
            )
            for blueprint in blueprints:
                self.register_blueprint(blueprint)
            if docs_blueprint is not None:
                self.register_blueprint(docs_blueprint)
            document = deepcopy(self.spec.to_dict())
            document["info"]["title"] = "NaijaNews Admin API"
            document["info"]["description"] = (
                "Same-origin only; all responses/errors no-store, noindex and no-referrer. "
                "Mutations require JSON, exact Origin and bound CSRF. Owner capabilities require "
                "fresh session/generation-bound step-up (<5 minutes); see x-permission/x-step-up."
            )
            app.extensions["admin_openapi"] = document
        finally:
            self.spec, self.flask_plugin, self.ma_plugin = public


db = SQLAlchemy(metadata=MetaData(naming_convention=NAMING_CONVENTION))
migrate = Migrate()
api = NaijaNewsApi()
cors = CORS()


class _RedisHolder:
    """Resolve an app-owned client; never close a shared pool on request teardown."""

    def init_app(self, app: Flask) -> None:
        if "redis" in app.extensions:
            raise RuntimeError("Redis is already initialised for this app.")
        client = Redis.from_url(
            app.config["REDIS_URL"],
            socket_connect_timeout=app.config["HEALTHCHECK_TIMEOUT_SECONDS"],
            socket_timeout=app.config["HEALTHCHECK_TIMEOUT_SECONDS"],
            decode_responses=True,
        )
        app.extensions["redis"] = client
        # No reference to app in the callback. Requests and FlaskTask keep app alive.
        # Redis returns borrowed connections after each command. Dispose the pool
        # only when its owning app is collected or at process exit.
        app.extensions["redis_finalizer"] = finalize(app, client.close)

    @property
    def client(self) -> Redis:
        # current_app.extensions is dict[str, t.Any]; the value is set in init_app.
        return current_app.extensions["redis"]  # type: ignore[no-any-return]

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self.client, name)

    def close_app(self, app: Flask) -> None:
        """Dispose a retired app once, AFTER all its requests/tasks have finished.

        This is not a Flask teardown callback: other contexts may still be using
        the app's pool. Normal processes rely on collection/process-exit cleanup.
        """
        app.extensions["redis_finalizer"]()


redis_client = _RedisHolder()


class _LimiterHolder:
    """One extension facade; Flask-Limiter's mutable backend belongs to each app."""

    def init_app(self, app: Flask) -> None:
        from app.core.public_http import (
            rate_breached,
            rate_exempt,
            search_rate_exempt,
            socket_peer,
        )

        if "public_limiter" in app.extensions:
            raise RuntimeError("Public limiter is already initialised for this app.")
        # Reuse the app-owned bounded Redis pool and its retirement lifecycle.
        app.config["RATELIMIT_STORAGE_OPTIONS"] = {
            "connection_pool": app.extensions["redis"].connection_pool,
            "wrap_exceptions": True,
        }
        client = Limiter(
            key_func=socket_peer,
            application_limits=[
                f"{app.config['PUBLIC_RATE_LIMIT_PER_MINUTE']} per minute",
                ApplicationLimit(
                    f"{app.config['SEARCH_RATE_LIMIT_PER_MINUTE']} per minute",
                    scope="search",
                    exempt_when=search_rate_exempt,
                ),
            ],
            application_limits_per_method=False,
            storage_uri=app.config["REDIS_URL"],
            strategy="fixed-window",
            key_prefix="public:rate_limits:v1",
            headers_enabled=False,
            swallow_errors=False,
            in_memory_fallback_enabled=False,
            on_breach=rate_breached,
            # Flask has no endpoint for 404/405. Never use a caller-controlled
            # path here: Flask-Limiter exempts identifiers ending in '.static'.
            request_identifier=lambda: request.endpoint or "public.unmatched",
        )
        client.request_filter(rate_exempt)
        client.init_app(app)
        app.extensions["public_limiter"] = client

    @property
    def client(self) -> Limiter:
        return cast(Limiter, current_app.extensions["public_limiter"])


limiter = _LimiterHolder()


def celery_init_app(app: Flask) -> Celery:
    """Create the Celery app bound to this Flask app.

    Every task runs inside ``app.app_context()``, so tasks can use ``db.session``
    and ``current_app.config`` exactly like request code. Pattern from the Flask docs.
    """

    class FlaskTask(Task):
        def __call__(self, *args: Any, **kwargs: Any) -> Any:
            with app.app_context():
                return self.run(*args, **kwargs)

    celery_app = Celery(app.name, task_cls=FlaskTask)
    celery_app.config_from_object(app.config["CELERY"])
    # Task modules the worker imports at startup. Add new modules in app/tasks/ here.
    celery_app.conf.include = list(app.config["CELERY_TASK_MODULES"])
    celery_app.set_default()
    app.extensions["celery"] = celery_app
    return celery_app


def init_extensions(app: Flask) -> None:
    from app.core.public_http import PUBLIC_CORS_PATH, READ_METHODS

    db.init_app(app)
    migrate.init_app(app, db, directory=str(app.config["MIGRATIONS_DIR"]))
    api.init_app(app)

    # Restrict CORS to the public API and to allowlisted origins only. No cookies
    # are sent cross-origin; the admin API (later) is same-origin and gets no CORS.
    @app.after_request
    def restrict_cors_methods(response: Response) -> Response:
        # Flask-CORS's methods option restricts preflight, not actual requests.
        # Registered first so this runs after its header hook, including errors.
        if request.method not in READ_METHODS:
            for name in list(response.headers.keys()):
                if name.lower().startswith("access-control-"):
                    response.headers.pop(name, None)
        return response

    cors.init_app(
        app,
        resources={
            PUBLIC_CORS_PATH: {
                "origins": [
                    re.compile(re.escape(origin) + r"\Z") for origin in app.config["CORS_ORIGINS"]
                ]
            }
        },
        supports_credentials=False,
        methods=["GET", "HEAD", "OPTIONS"],
        allow_headers=["Content-Type", "X-Request-ID", "If-None-Match"],
        expose_headers=[
            "X-Request-ID",
            "ETag",
            "Retry-After",
            "Age",
            "Date",
            "Cache-Control",
            "Expires",
        ],
        max_age=600,
        always_send=False,
        intercept_exceptions=False,
    )
    redis_client.init_app(app)
    limiter.init_app(app)
    celery_init_app(app)
