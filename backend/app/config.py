"""Application configuration.

Environment-backed settings are read here; quality-gated settings are code constants.
In development, a ``.env`` file at
the repository root (or ``backend/``) is loaded by python-dotenv before these
classes are read. Real environment variables always take precedence over ``.env``.

Select a config with ``APP_ENV`` (``development`` | ``testing`` | ``production``).
"""

from __future__ import annotations

import base64
import binascii
import json
import math
import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from celery.schedules import crontab
from dotenv import load_dotenv

if TYPE_CHECKING:
    from app.core.admin_country import CountryLookup
    from app.core.credentials import Keyring

_BACKEND_DIR = Path(__file__).resolve().parent.parent

# override=False: values already in the environment (Docker, CI, shell) win.
load_dotenv(_BACKEND_DIR.parent / ".env", override=False)
load_dotenv(_BACKEND_DIR / ".env", override=False)

INSECURE_SECRET_KEY = "dev-insecure-change-me"  # noqa: S105 - sentinel rejected in production  # nosec B105


def _env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


def _env_bool(name: str, default: bool) -> bool:
    value = _env(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_list(name: str, default: str = "") -> list[str]:
    raw = _env(name, default) or ""
    return [item.strip() for item in raw.split(",") if item.strip()]


class ConfigError(RuntimeError):
    """Raised at startup when configuration is unsafe or incomplete."""


class BaseConfig:
    """Settings shared by every environment.

    Values are read when the class body executes (import time). ``create_app``
    accepts an ``overrides`` mapping for tests instead of mutating os.environ.
    """

    APP_ENV = "base"
    ADMIN_CREDENTIALS_ENABLED = _env_bool("ADMIN_CREDENTIALS_ENABLED", False)
    ADMIN_CREDENTIAL_KEY_ID = _env("ADMIN_CREDENTIAL_KEY_ID", "")
    ADMIN_CREDENTIAL_KEYS = _env("ADMIN_CREDENTIAL_KEYS", "")
    ADMIN_ORIGIN = _env("ADMIN_ORIGIN", "")
    ADMIN_DOCS_ENABLED = _env_bool("ADMIN_DOCS_ENABLED", False)
    ADMIN_NOTIFICATION_PROVIDER = _env("ADMIN_NOTIFICATION_PROVIDER", "disabled")
    ADMIN_NOTIFICATION_SES_REGION = _env("ADMIN_NOTIFICATION_SES_REGION", "")
    ADMIN_NOTIFICATION_FROM = _env("ADMIN_NOTIFICATION_FROM", "")
    ADMIN_INVITE_DELIVERY_KEY_ID = _env("ADMIN_INVITE_DELIVERY_KEY_ID", "")
    ADMIN_INVITE_DELIVERY_KEYS = _env("ADMIN_INVITE_DELIVERY_KEYS", "")
    ADMIN_COUNTRY_DATABASE = _env("ADMIN_COUNTRY_DATABASE", "")
    ADMIN_COUNTRY_SHA256 = _env("ADMIN_COUNTRY_SHA256", "")
    # Code-reviewed exact ingress peers only; never trust X-Forwarded-For globally.
    ADMIN_TRUSTED_INGRESS_PEERS: tuple[str, ...] = ()
    DEBUG = False
    TESTING = False

    SECRET_KEY = _env("SECRET_KEY", INSECURE_SECRET_KEY)
    APP_VERSION = _env("APP_VERSION", "0.1.0-dev")
    MIGRATIONS_DIR = _BACKEND_DIR / "migrations"

    # Quality-gated clustering settings. Changes must pass the labelled gate;
    # these are code-reviewed settings, not env/dashboard operational controls.
    CLUSTERING_TITLE_WEIGHT = 0.6
    CLUSTERING_TAG_WEIGHT = 0.4
    # Development-only selection: precision 55/58, recall 55/75; see Stage 3.4 evidence.
    CLUSTERING_JOIN_THRESHOLD = 0.30
    CLUSTERING_SUGGESTION_THRESHOLD = 0.25
    CLUSTERING_WINDOW_HOURS = 36.0
    CLUSTERING_SCORE_HALF_LIFE_HOURS = 6.0
    CLUSTERING_BATCH_SIZE = 500

    # Security-gated internal delivery; keep off until the Phase 7 receiver exists.
    REVALIDATION_ENABLED = _env_bool("REVALIDATION_ENABLED", False)
    REVALIDATION_FRONTEND_ORIGIN = _env("REVALIDATION_FRONTEND_ORIGIN", "http://frontend:3000")
    REVALIDATION_SECRET = _env("REVALIDATION_SECRET", "")

    # --- Database (Flask-SQLAlchemy) -------------------------------------------------
    SQLALCHEMY_DATABASE_URI = _env("DATABASE_URL")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,  # drop dead connections after Postgres restarts
        "pool_recycle": 1800,
        "pool_timeout": 5,
        # Without this, an unreachable host can block a request (or a probe) indefinitely.
        "connect_args": {"connect_timeout": 3},
    }

    # --- Redis / Celery ----------------------------------------------------------------
    REDIS_URL = _env("REDIS_URL", "redis://localhost:6379/0")
    CELERY: dict[str, object] = {
        "broker_url": _env("CELERY_BROKER_URL", REDIS_URL),
        "result_backend": _env("CELERY_RESULT_BACKEND", REDIS_URL),
        "task_ignore_result": True,
        "task_serializer": "json",
        "result_serializer": "json",
        "accept_content": ["json"],  # never pickle: untrusted payloads must not execute code
        "timezone": "UTC",
        "enable_utc": True,
        "task_acks_late": True,
        "worker_prefetch_multiplier": 1,
        "broker_connection_retry_on_startup": True,
        "task_routes": {
            "ingestion.*": {"queue": "ingestion"},
            "clustering.*": {"queue": "clustering"},
            "maintenance.*": {"queue": "maintenance"},
        },
        "beat_schedule": {
            "recover-admin-notifications": {
                "task": "admin_notifications.dispatch",
                "schedule": 30.0,
                "options": {"queue": "celery", "expires": 30},
            },
            "schedule-due-feeds-every-minute": {
                "task": "ingestion.schedule_due_feeds",
                "schedule": 60.0,
            },
            "prune-expired-data-daily": {
                "task": "maintenance.prune_expired_data",
                "schedule": crontab(hour=2, minute=0),  # 03:00 WAT (UTC+1)
            },
            "recover-pending-revalidation": {
                "task": "revalidation.flush_pending",
                "schedule": 5.0,
                "options": {"queue": "celery"},
            },
        },
    }
    CELERY_TASK_MODULES = (
        "app.tasks.health",
        "app.tasks.ingestion",
        "app.tasks.maintenance",
        "app.tasks.revalidate",
        "app.tasks.notifications",
    )

    # --- API / OpenAPI (Flask-Smorest) -------------------------------------------------
    API_TITLE = "NaijaNews API"
    API_VERSION = "v1"
    OPENAPI_VERSION = "3.0.3"
    OPENAPI_URL_PREFIX = "/"
    OPENAPI_JSON_PATH = "api/v1/openapi.json"
    OPENAPI_SWAGGER_UI_PATH = "docs"
    OPENAPI_SWAGGER_UI_URL = "https://cdn.jsdelivr.net/npm/swagger-ui-dist@5.17.14/"
    API_DOCS_ENABLED = _env_bool("API_DOCS_ENABLED", True)

    # --- CORS --------------------------------------------------------------------------
    CORS_ORIGINS = _env_list("CORS_ORIGINS", "http://localhost:3000")

    # ADR 0004 security policy: shared Redis fixed window, never a local fallback.
    PUBLIC_RATE_LIMIT_PER_MINUTE = 120
    # ADR 0010: additional Redis budget shared by search/query-mode reads.
    SEARCH_RATE_LIMIT_PER_MINUTE = 30
    # ADR 0010: shared across search preparation, matching and projection statements.
    SEARCH_SQL_BUDGET_MS = 2000
    RATELIMIT_ENABLED = True

    # --- Logging -----------------------------------------------------------------------
    LOG_LEVEL = (_env("LOG_LEVEL", "INFO") or "INFO").upper()
    LOG_JSON = _env_bool("LOG_JSON", True)

    # Health checks: max seconds to wait on each dependency.
    HEALTHCHECK_TIMEOUT_SECONDS = 2.0


class DevelopmentConfig(BaseConfig):
    APP_ENV = "development"
    DEBUG = True
    LOG_JSON = _env_bool("LOG_JSON", False)  # readable logs locally


class TestingConfig(BaseConfig):
    APP_ENV = "testing"
    TESTING = True
    # Unit/API tests open no network connections. Dedicated real-Redis cases
    # explicitly enable this policy and are required by the integration gate.
    RATELIMIT_ENABLED = False
    SECRET_KEY = "test-secret-key"  # noqa: S105 - test-only key  # nosec B105
    # Unit tests never open a connection. Integration tests set TEST_DATABASE_URL.
    SQLALCHEMY_DATABASE_URI = _env(
        "TEST_DATABASE_URL", "postgresql+psycopg://test:test@localhost:5432/naijanews_test"
    )
    REDIS_URL = _env("TEST_REDIS_URL", "redis://localhost:6379/15")
    CELERY = {
        **BaseConfig.CELERY,
        "broker_url": "memory://",
        "result_backend": "cache+memory://",
        "task_always_eager": True,
    }
    CORS_ORIGINS = ["http://localhost:3000"]
    LOG_JSON = False
    LOG_LEVEL = "WARNING"


class ProductionConfig(BaseConfig):
    APP_ENV = "production"
    API_DOCS_ENABLED = _env_bool("API_DOCS_ENABLED", False)


CONFIGS: dict[str, type[BaseConfig]] = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}


def get_config(name: str | None = None) -> type[BaseConfig]:
    name = name or _env("APP_ENV", "development")
    try:
        return CONFIGS[name]  # type: ignore[index]
    except KeyError as exc:
        raise ConfigError(f"Unknown APP_ENV {name!r}; expected one of {sorted(CONFIGS)}") from exc


def validate_config(config: dict[str, Any]) -> None:
    """Fail fast on unsafe or incomplete settings. Called by create_app()."""
    if not config.get("SQLALCHEMY_DATABASE_URI"):
        raise ConfigError("DATABASE_URL is not set.")
    if type(config.get("ADMIN_CREDENTIALS_ENABLED")) is not bool:
        raise ConfigError("ADMIN_CREDENTIALS_ENABLED must be boolean.")
    if config["ADMIN_CREDENTIALS_ENABLED"]:
        credential_keyring(config)
    if type(config.get("ADMIN_DOCS_ENABLED")) is not bool:
        raise ConfigError("ADMIN_DOCS_ENABLED must be boolean.")
    admin_origin = config.get("ADMIN_ORIGIN")
    if not isinstance(admin_origin, str):
        raise ConfigError("ADMIN_ORIGIN must be an exact HTTPS origin or empty.")
    if admin_origin:
        try:
            parts = urlsplit(admin_origin)
            admin_valid = (
                parts.scheme == "https"
                and bool(parts.hostname)
                and parts.username is None
                and parts.password is None
                and not parts.path
                and not parts.query
                and not parts.fragment
                and (parts.port is None or 1 <= parts.port <= 65535)
                and admin_origin == f"https://{parts.netloc}"
                and "\\" not in admin_origin
                and not any(ord(c) <= 32 for c in admin_origin)
            )
        except ValueError:
            admin_valid = False
        if not admin_valid:
            raise ConfigError("ADMIN_ORIGIN must be an exact HTTPS origin or empty.")
    if config["ADMIN_DOCS_ENABLED"] and not admin_origin:
        raise ConfigError("Enabled admin docs require an exact HTTPS ADMIN_ORIGIN.")
    from ipaddress import ip_address

    peers = config.get("ADMIN_TRUSTED_INGRESS_PEERS")
    try:
        if not isinstance(peers, tuple) or any(str(ip_address(peer)) != peer for peer in peers):
            raise ValueError("Invalid ingress peers")
    except (ValueError, TypeError):
        raise ConfigError("Admin ingress peers must be reviewed exact IP addresses.") from None
    validate_revalidation_origin(config.get("REVALIDATION_FRONTEND_ORIGIN"))
    if not isinstance(config.get("REVALIDATION_ENABLED"), bool):
        raise ConfigError("REVALIDATION_ENABLED must be a boolean.")
    if config["REVALIDATION_ENABLED"]:
        secret = config.get("REVALIDATION_SECRET")
        if not isinstance(secret, str) or len(secret) < 32 or secret.startswith("change-me"):
            raise ConfigError(
                "Enabled revalidation requires a non-placeholder secret of at least 32 characters."
            )

    clustering = (
        "CLUSTERING_TITLE_WEIGHT",
        "CLUSTERING_TAG_WEIGHT",
        "CLUSTERING_JOIN_THRESHOLD",
        "CLUSTERING_SUGGESTION_THRESHOLD",
        "CLUSTERING_WINDOW_HOURS",
        "CLUSTERING_SCORE_HALF_LIFE_HOURS",
    )
    for key in clustering:
        value = config.get(key)
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
        ):
            raise ConfigError(f"{key} must be a finite number.")
    if (
        not 0 <= config["CLUSTERING_TITLE_WEIGHT"] <= 1
        or not 0 <= config["CLUSTERING_TAG_WEIGHT"] <= 1
        or not math.isclose(
            config["CLUSTERING_TITLE_WEIGHT"] + config["CLUSTERING_TAG_WEIGHT"], 1.0
        )
        or not 0
        <= config["CLUSTERING_SUGGESTION_THRESHOLD"]
        < config["CLUSTERING_JOIN_THRESHOLD"]
        <= 1
        or config["CLUSTERING_WINDOW_HOURS"] <= 0
        or config["CLUSTERING_SCORE_HALF_LIFE_HOURS"] <= 0
    ):
        raise ConfigError("Invalid clustering weights, thresholds, or time window.")
    batch_size = config.get("CLUSTERING_BATCH_SIZE")
    if (
        isinstance(batch_size, bool)
        or not isinstance(batch_size, int)
        or not 1 <= batch_size <= 1000
    ):
        raise ConfigError("CLUSTERING_BATCH_SIZE must be an integer between 1 and 1000.")

    quota = config.get("PUBLIC_RATE_LIMIT_PER_MINUTE")
    if type(quota) is not int or not 1 <= quota <= 120:
        raise ConfigError("PUBLIC_RATE_LIMIT_PER_MINUTE must be an integer from 1 through 120.")
    search_quota = config.get("SEARCH_RATE_LIMIT_PER_MINUTE")
    if type(search_quota) is not int or not 1 <= search_quota <= 30:
        raise ConfigError("SEARCH_RATE_LIMIT_PER_MINUTE must be an integer from 1 through 30.")
    search_budget = config.get("SEARCH_SQL_BUDGET_MS")
    if type(search_budget) is not int or not 1 <= search_budget <= 2000:
        raise ConfigError("SEARCH_SQL_BUDGET_MS must be an integer from 1 through 2000.")
    if type(config.get("RATELIMIT_ENABLED")) is not bool or (
        config.get("APP_ENV") != "testing" and not config["RATELIMIT_ENABLED"]
    ):
        raise ConfigError("Rate limiting may only be disabled in testing.")

    origins = config.get("CORS_ORIGINS")
    if not isinstance(origins, list) or any(not isinstance(o, str) for o in origins):
        raise ConfigError("CORS_ORIGINS must be a list of explicit origins.")
    for origin in origins:
        try:
            parts = urlsplit(origin)
            valid = (
                parts.scheme in {"http", "https"}
                and parts.hostname
                and parts.username is None
                and parts.password is None
                and not parts.path
                and not parts.query
                and not parts.fragment
                and origin == f"{parts.scheme}://{parts.netloc}"
                and (parts.port is None or 1 <= parts.port <= 65535)
                and "*" not in origin
                and "\\" not in origin
                and not any(ord(c) <= 32 for c in origin)
            )
        except ValueError:
            valid = False
        if not valid:
            raise ConfigError(
                f"Invalid CORS origin {origin!r}: use scheme://host[:port] with no trailing slash."
            )

    if config.get("APP_ENV") == "production":
        secret = config.get("SECRET_KEY") or ""
        if secret == INSECURE_SECRET_KEY or len(secret) < 32:
            raise ConfigError("SECRET_KEY must be set to a random value of 32+ characters.")
        if config.get("DEBUG"):
            raise ConfigError("DEBUG must be off in production.")
        insecure = [o for o in origins if o.startswith("http://")]
        if insecure:
            raise ConfigError(f"Production CORS origins must use https: {insecure}")


def credential_keyring(config: Mapping[str, Any]) -> Keyring:
    """Deployment injects a versioned base64 keyring; errors never echo keys."""
    # core/__init__ imports the security helpers, which depend on this module.
    # Defer the runtime import until configuration has finished loading.
    from app.core.credentials import Keyring

    try:
        encoded = json.loads(config["ADMIN_CREDENTIAL_KEYS"])
        if not isinstance(encoded, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in encoded.items()
        ):
            raise ValueError("Invalid keyring")
        keys = {key: base64.b64decode(value, validate=True) for key, value in encoded.items()}
        return Keyring(config["ADMIN_CREDENTIAL_KEY_ID"], keys)
    except (ValueError, TypeError, KeyError, binascii.Error):
        raise ConfigError(
            "Enabled admin credentials require a valid 32-byte keyring and active key ID."
        ) from None


def invite_delivery_keyring(config: Mapping[str, Any]) -> Keyring:
    try:
        ring = credential_keyring(
            {
                "ADMIN_CREDENTIAL_KEY_ID": config["ADMIN_INVITE_DELIVERY_KEY_ID"],
                "ADMIN_CREDENTIAL_KEYS": config["ADMIN_INVITE_DELIVERY_KEYS"],
            }
        )
        credentials = credential_keyring(config)
        if set(ring.keys.values()) & set(credentials.keys.values()):
            raise ValueError("Keys must be independent")
    except (ConfigError, ValueError, KeyError):
        raise ConfigError("SES delivery requires a distinct, versioned invite keyring.") from None
    return ring


def configure_admin_delivery(config: Mapping[str, Any]) -> CountryLookup | None:
    """Validate safety settings and load the offline country dataset once per app."""
    from marshmallow import ValidationError
    from marshmallow.validate import Email
    from maxminddb.errors import InvalidDatabaseError

    from app.core.admin_country import load_country_lookup

    provider = config["ADMIN_NOTIFICATION_PROVIDER"]
    production = config["APP_ENV"] == "production"
    if provider not in ("disabled", "console", "ses"):
        raise ConfigError("Invalid admin notification provider.")
    if provider == "console" and production:
        raise ConfigError("Console notification delivery is unavailable in production.")
    if provider == "ses":
        region, sender = config["ADMIN_NOTIFICATION_SES_REGION"], config["ADMIN_NOTIFICATION_FROM"]
        if (
            not production
            or not config["ADMIN_CREDENTIALS_ENABLED"]
            or not config["ADMIN_ORIGIN"]
            or not isinstance(region, str)
            or not re.fullmatch(r"[a-z]{2}-[a-z]+-[1-9][0-9]?", region)
            or not isinstance(sender, str)
            or not sender.isascii()
            or not 3 <= len(sender) <= 254
        ):
            raise ConfigError("SES requires production admin configuration, region and sender.")
        try:
            Email()(sender)
        except ValidationError:
            raise ConfigError("Invalid SES sender address.") from None
    path, digest = config["ADMIN_COUNTRY_DATABASE"], config["ADMIN_COUNTRY_SHA256"]
    if path == digest == "" and not (production and config["ADMIN_CREDENTIALS_ENABLED"]):
        return None
    if (
        not isinstance(path, str)
        or not Path(path).is_absolute()
        or not isinstance(digest, str)
        or not re.fullmatch(r"[0-9a-f]{64}", digest)
    ):
        raise ConfigError("Admin country lookup requires an absolute MMDB path and SHA-256.")
    try:
        return load_country_lookup(Path(path), digest)
    except (OSError, ValueError, InvalidDatabaseError):
        raise ConfigError("Cannot load the configured admin country dataset.") from None


def validate_revalidation_origin(value: object) -> str:
    """Only a deployment-configured HTTP(S) origin; the transport fixes its path."""
    if (
        not isinstance(value, str)
        or len(value) > 2000
        or "\\" in value
        or any(ord(c) <= 32 for c in value)
    ):
        raise ConfigError("Invalid internal revalidation origin.")
    try:
        parts = urlsplit(value)
        port = parts.port
        valid = (
            parts.scheme in {"http", "https"}
            and parts.hostname
            and parts.username is None
            and parts.password is None
            and not parts.query
            and not parts.fragment
            and parts.path in {"", "/"}
            and (port is None or 1 <= port <= 65535)
        )
    except ValueError as exc:
        raise ConfigError("Invalid internal revalidation origin.") from exc
    if not valid:
        raise ConfigError(
            "Revalidation requires an origin without credentials, path, query, or fragment."
        )
    return value.rstrip("/")
