"""NaijaNews backend: Flask application factory."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from flask import Flask

from app.config import configure_admin_delivery, get_config, validate_config


def create_app(config_name: str | None = None, overrides: Mapping[str, Any] | None = None) -> Flask:
    """Build and configure a Flask app.

    Args:
        config_name: ``development`` | ``testing`` | ``production``. Defaults to ``APP_ENV``.
        overrides: Extra config values applied last (used by tests).
    """
    app = Flask(__name__)
    app.config.from_object(get_config(config_name))
    if overrides:
        app.config.update(overrides)

    if not app.config["API_DOCS_ENABLED"]:
        # Flask-Smorest serves neither the spec nor Swagger UI without a URL prefix.
        app.config["OPENAPI_URL_PREFIX"] = None

    validate_config(app.config)
    country_lookup = configure_admin_delivery(app.config)
    if country_lookup is not None:
        app.extensions["admin_country_lookup"] = country_lookup
    notification_provider = app.config["ADMIN_NOTIFICATION_PROVIDER"]
    if notification_provider == "ses":
        from app.config import invite_delivery_keyring
        from app.core.admin_mail import SesMail

        app.extensions["admin_invite_delivery_keyring"] = invite_delivery_keyring(app.config)
        app.extensions["admin_mail"] = SesMail(
            app.config["ADMIN_NOTIFICATION_SES_REGION"], app.config["ADMIN_NOTIFICATION_FROM"]
        )
    elif notification_provider == "console":
        from app.core.admin_mail import ConsoleMail

        app.extensions["admin_mail"] = ConsoleMail()
    if app.config["ADMIN_CREDENTIALS_ENABLED"]:
        from app.config import credential_keyring

        app.extensions["admin_credential_keyring"] = credential_keyring(app.config)
    # Copy the schedule per app; disabled delivery must not publish no-op jobs.
    celery_config = app.config["CELERY"]
    beat_schedule = dict(celery_config.get("beat_schedule", {}))
    if not app.config["REVALIDATION_ENABLED"]:
        beat_schedule.pop("recover-pending-revalidation", None)
    if notification_provider == "disabled":
        beat_schedule.pop("recover-admin-notifications", None)
    app.config["CELERY"] = {**celery_config, "beat_schedule": beat_schedule}

    # Imported here so config (and python-dotenv) is loaded before extensions.
    from app.api.v1 import register_blueprints
    from app.errors import register_error_handlers
    from app.extensions import api, init_extensions
    from app.logging_config import configure_logging
    from app.schemas.common import ProblemSchema

    configure_logging(app)
    # Smorest registers this schema during init_app; setting it afterward makes
    # the first process export differ from later factory-created applications.
    api.ERROR_SCHEMA = ProblemSchema
    init_extensions(app)
    api.spec.components.response(
        "DEFAULT_PROBLEM",
        {
            "description": "Problem details",
            "content": {"application/problem+json": {"schema": ProblemSchema}},
        },
    )
    register_error_handlers(app)  # after api.init_app(): replaces Smorest's handler
    register_blueprints(api)
    from app.api.v1.admin import BLUEPRINTS as ADMIN_BLUEPRINTS

    docs_blueprint = None
    if app.config["ADMIN_DOCS_ENABLED"]:
        from app.api.v1.admin.spec import blp as docs_blueprint

    api.register_admin_contracts(app, ADMIN_BLUEPRINTS, ProblemSchema, docs_blueprint)

    from app.cli import register_cli

    register_cli(app)

    from app import models  # noqa: F401  (registers tables with the metadata for migrations)
    from app.core.cache import init_cache
    from app.services.revalidation import queue_revalidation
    from app.services.tags import init_dictionary_invalidation

    def schedule_revalidation(delay: float, ticket: str) -> None:
        # Eager Celery ignores countdown; never recursively deliver a future job
        # inline in an after-commit callback. Tests inject a scheduling spy.
        if app.config["CELERY"].get("task_always_eager", False):
            raise RuntimeError("Revalidation delivery requires an asynchronous worker")
        app.extensions["celery"].send_task(
            "revalidation.flush_pending", args=[ticket], countdown=delay, queue="celery"
        )

    app.extensions["revalidation_schedule"] = schedule_revalidation

    def wake_admin_notifications() -> None:
        if not app.config["CELERY"].get("task_always_eager", False):
            celery = app.extensions["celery"]
            with celery.connection_for_write(
                connect_timeout=2,
                transport_options={"socket_connect_timeout": 2, "socket_timeout": 2},
            ) as connection:
                celery.send_task(
                    "admin_notifications.dispatch",
                    queue="celery",
                    expires=30,
                    retry=False,
                    connection=connection,
                )

    app.extensions["admin_notification_wakeup"] = wake_admin_notifications
    init_cache(app, queue_revalidation)
    init_dictionary_invalidation()
    from app.services.metadata import init_metadata_invalidation

    init_metadata_invalidation()

    from app.core.http_cache import init_http_cache

    init_http_cache(app)

    from app.services.admin_security import init_app as init_admin_security
    from app.services.admin_security import validate_registration

    init_admin_security(app)
    validate_registration(app)

    return app
