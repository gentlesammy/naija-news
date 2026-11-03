"""NaijaNews backend: Flask application factory."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from flask import Flask

from app.config import get_config, validate_config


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

    # Imported here so config (and python-dotenv) is loaded before extensions.
    from app.api.v1 import register_blueprints
    from app.errors import register_error_handlers
    from app.extensions import api, init_extensions
    from app.logging_config import configure_logging
    from app.schemas.common import ProblemSchema

    configure_logging(app)
    init_extensions(app)
    api.ERROR_SCHEMA = ProblemSchema
    api.spec.components.response(
        "DEFAULT_PROBLEM",
        {
            "description": "Problem details",
            "content": {"application/problem+json": {"schema": ProblemSchema}},
        },
    )
    register_error_handlers(app)  # after api.init_app(): replaces Smorest's handler
    register_blueprints(api)

    from app.cli import register_cli

    register_cli(app)

    from app import models  # noqa: F401  (registers tables with the metadata for migrations)

    return app
