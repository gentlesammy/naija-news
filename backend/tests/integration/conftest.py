"""Integration test fixtures for database and transaction isolation."""

from __future__ import annotations

from collections.abc import Generator

import pytest
from flask import Flask
from sqlalchemy import text

from app import create_app
from app.extensions import db

_TABLES_TO_TRUNCATE = (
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
    "images",
    "categories",
)


@pytest.fixture
def integration_app() -> Generator[Flask, None, None]:
    """Flask application configured for integration testing against PostgreSQL."""
    app = create_app("testing")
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
