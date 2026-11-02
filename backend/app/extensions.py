"""Flask extension instances.

Each extension is created once here, unbound, and attached to the app in
``create_app()`` via ``init_extensions()``. Import these objects anywhere; never
instantiate a second copy.
"""

from __future__ import annotations

from typing import Any
from weakref import finalize

from celery import Celery, Task
from flask import Flask, current_app
from flask_cors import CORS
from flask_migrate import Migrate
from flask_smorest import Api
from flask_sqlalchemy import SQLAlchemy
from redis import Redis
from sqlalchemy import MetaData

from app.schemas.common import ProblemSchema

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

    ERROR_SCHEMA = ProblemSchema
    DEFAULT_ERROR_RESPONSE_NAME = "DEFAULT_PROBLEM"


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

    def close_app(self, app: Flask) -> None:
        """Dispose a retired app once, AFTER all its requests/tasks have finished.

        This is not a Flask teardown callback: other contexts may still be using
        the app's pool. Normal processes rely on collection/process-exit cleanup.
        """
        app.extensions["redis_finalizer"]()


redis_client = _RedisHolder()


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
    db.init_app(app)
    migrate.init_app(app, db, directory=str(app.config["MIGRATIONS_DIR"]))
    api.init_app(app)
    api.spec.components.response(
        "DEFAULT_PROBLEM",
        {
            "description": "Problem details",
            "content": {"application/problem+json": {"schema": ProblemSchema}},
        },
    )
    # Restrict CORS to the public API and to allowlisted origins only. No cookies
    # are sent cross-origin; the admin API (later) is same-origin and gets no CORS.
    cors.init_app(
        app,
        resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}},
        supports_credentials=False,
        methods=["GET", "HEAD", "OPTIONS"],
        allow_headers=["Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID", "ETag", "Retry-After"],
        max_age=600,
    )
    redis_client.init_app(app)
    celery_init_app(app)
