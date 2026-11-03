"""Integration tests for the idempotent, insert-only seed service."""

from __future__ import annotations

import pytest

from app.extensions import db
from app.models.categories import Category
from app.models.publishers import Feed, Publisher
from app.models.tags import Tag
from app.services.seed import seed_all

pytestmark = [pytest.mark.integration]


def test_seed_dry_run_does_not_commit(integration_app: object, clean_database: None) -> None:
    """A dry-run seed reports inserted entities but commits zero records."""
    counts = seed_all(dry_run=True)

    assert counts["categories"] == 11
    assert counts["publishers"] == 10
    assert counts["feeds"] == 10
    assert counts["tags"] > 0
    assert counts["tag_aliases"] > 0

    # Verify database remains empty
    assert len(db.session.execute(db.select(Category)).scalars().all()) == 0
    assert len(db.session.execute(db.select(Publisher)).scalars().all()) == 0
    assert len(db.session.execute(db.select(Feed)).scalars().all()) == 0
    assert len(db.session.execute(db.select(Tag)).scalars().all()) == 0


def test_seed_populates_launch_data(integration_app: object, clean_database: None) -> None:
    """Running seed_all populates expected launch categories, publishers, feeds, and tags."""
    counts = seed_all(dry_run=False)

    assert counts["categories"] == 11
    assert counts["publishers"] == 10
    assert counts["feeds"] == 10
    assert counts["tags"] >= 80
    assert counts["tag_aliases"] >= 200

    # Verify database counts match
    categories = db.session.execute(db.select(Category)).scalars().all()
    publishers = db.session.execute(db.select(Publisher)).scalars().all()
    feeds = db.session.execute(db.select(Feed)).scalars().all()
    tags = db.session.execute(db.select(Tag)).scalars().all()

    assert len(categories) == 11
    assert len(publishers) == 10
    assert len(feeds) == 10
    assert len(tags) == counts["tags"]

    # Verify feeds have publishers and approval status
    for feed in feeds:
        assert feed.publisher is not None
        assert feed.approval_status == "approved"
        assert feed.is_active is True


def test_seed_is_idempotent(integration_app: object, clean_database: None) -> None:
    """Consecutive seed_all runs insert 0 duplicate rows."""
    first_run = seed_all(dry_run=False)
    assert first_run["categories"] == 11

    # Second run immediately following
    second_run = seed_all(dry_run=False)
    assert second_run["categories"] == 0
    assert second_run["publishers"] == 0
    assert second_run["feeds"] == 0
    assert second_run["tags"] == 0
    assert second_run["tag_aliases"] == 0

    # Ensure total counts did not double
    categories = db.session.execute(db.select(Category)).scalars().all()
    publishers = db.session.execute(db.select(Publisher)).scalars().all()
    assert len(categories) == 11
    assert len(publishers) == 10


def test_seed_is_insert_only_and_preserves_modifications(
    integration_app: object, clean_database: None
) -> None:
    """Seed never mutates or reverts custom edits on existing records."""
    seed_all(dry_run=False)

    # Modify an existing category's keywords
    cat = (
        db.session.execute(db.select(Category).where(Category.slug == "politics")).scalars().first()
    )
    assert cat is not None
    cat.keywords = ["custom_keyword_1", "custom_keyword_2"]
    db.session.commit()

    # Re-run seed
    seed_all(dry_run=False)

    # Confirm the modification was preserved
    refreshed_cat = (
        db.session.execute(db.select(Category).where(Category.slug == "politics")).scalars().first()
    )
    assert refreshed_cat is not None
    assert refreshed_cat.keywords == ["custom_keyword_1", "custom_keyword_2"]
