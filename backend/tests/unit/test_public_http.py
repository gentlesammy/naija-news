"""Security configuration rejects silent weakening and regex-like origins."""

import pytest

from app import create_app
from app.config import ConfigError


@pytest.mark.parametrize("quota", [0, -1, 121, True, "120"])
def test_invalid_public_quota_is_rejected(quota):
    with pytest.raises(ConfigError, match="PUBLIC_RATE_LIMIT_PER_MINUTE"):
        create_app("testing", {"PUBLIC_RATE_LIMIT_PER_MINUTE": quota})


@pytest.mark.parametrize("quota", [0, -1, 31, True, "30", 30.0, None])
def test_invalid_search_quota_is_rejected(quota):
    with pytest.raises(ConfigError, match="SEARCH_RATE_LIMIT_PER_MINUTE"):
        create_app("testing", {"SEARCH_RATE_LIMIT_PER_MINUTE": quota})


@pytest.mark.parametrize(
    "origin",
    [
        "*",
        "https://*.example.com",
        "https://user:pass@example.com",
        "https://example.com/path",
        "https://example.com?x=1",
        "https://example.com#fragment",
        "https://example.com:bad",
        "https://",
    ],
)
def test_only_explicit_origin_values_are_accepted(origin):
    with pytest.raises(ConfigError, match="CORS"):
        create_app("testing", {"CORS_ORIGINS": [origin]})


def test_rate_limiting_cannot_be_disabled_in_development():
    with pytest.raises(ConfigError, match="only be disabled in testing"):
        create_app(
            "development",
            {
                "RATELIMIT_ENABLED": False,
                # CI has no development .env; this validation test opens no connection.
                "SQLALCHEMY_DATABASE_URI": "postgresql+psycopg://test:test@localhost/naijanews_test",
            },
        )
