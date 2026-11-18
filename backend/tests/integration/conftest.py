"""Integration test fixtures for database and transaction isolation."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy import text
from werkzeug.test import TestResponse

from app import create_app
from app.extensions import db
from tests.integration.admin_fixtures import admin_state as admin_state
from tests.integration.admin_fixtures import guarded_routes as guarded_routes

_TABLES_TO_TRUNCATE = (
    "notification_intents",
    "audit_log",
    "admin_challenges",
    "admin_sessions",
    "admin_recovery_codes",
    "admin_invites",
    "admin_users",
    "review_items",
    "unmapped_label_observations",
    "article_flags",
    "article_tags",
    "article_categories",
    "rejected_items",
    "cluster_decisions",
    "fetch_runs",
    "articles",
    "story_clusters",
    "tag_aliases",
    "tags",
    "category_mappings",
    "feeds",
    "publishers",
    "categories",
)


class IsolatedHTTPClient(FlaskClient):
    """A WSGI request owns its app/session context, independent of fixture writers."""

    def __init__(self, *args: Any, isolate_app_context: bool = True, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.isolate_app_context = isolate_app_context

    def open(self, *args: Any, **kwargs: Any) -> TestResponse:
        if self.isolate_app_context:
            with self.application.app_context():
                return super().open(*args, **kwargs)
        return super().open(*args, **kwargs)


@pytest.fixture
def integration_app() -> Generator[Flask, None, None]:
    """Flask application configured for integration testing against PostgreSQL."""
    app = create_app("testing")
    app.test_client_class = IsolatedHTTPClient
    with app.app_context():
        yield app


def _truncate_tables() -> None:
    """TRUNCATE all application tables with RESTART IDENTITY CASCADE."""
    db.session.rollback()
    truncate_sql = f"TRUNCATE TABLE {', '.join(_TABLES_TO_TRUNCATE)} RESTART IDENTITY CASCADE;"
    try:
        db.session.execute(text(truncate_sql))
        db.session.execute(text("UPDATE public_read_state SET last_arrival_seq = 0 WHERE id = 1"))
        db.session.commit()
    except Exception:
        db.session.rollback()


@pytest.fixture
def clean_database(integration_app: Flask) -> Generator[None, None, None]:
    """Clean all tables before and after an integration test."""
    _truncate_tables()
    yield
    db.session.rollback()
    _truncate_tables()
