"""Real PostgreSQL integrity guarantees supporting classification and review."""

from datetime import date, timedelta

import pytest
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.categories import Category, CategoryMapping, UnmappedLabelObservation
from app.models.reviews import ReviewItem
from tests.factories import create_category, create_feed

pytestmark = pytest.mark.integration


def test_global_mapping_null_scope_is_unique(integration_app: object, clean_database: None) -> None:
    category = create_category()
    db.session.add(
        CategoryMapping(scope="global", source_label_normalised="metro", category=category)
    )
    db.session.flush()
    with pytest.raises(IntegrityError), db.session.begin_nested():
        db.session.add(
            CategoryMapping(scope="global", source_label_normalised="metro", category=category)
        )
        db.session.flush()


@pytest.mark.parametrize(
    ("scope", "scope_id", "ignored", "has_category"),
    [
        ("global", 1, False, True),
        ("feed", None, False, True),
        ("publisher", -1, False, True),
        ("unknown", None, False, True),
        ("global", None, True, True),
        ("global", None, False, False),
    ],
)
def test_invalid_mappings_fail_at_database_boundary(
    integration_app: object,
    clean_database: None,
    scope: str,
    scope_id: int | None,
    ignored: bool,
    has_category: bool,
) -> None:
    category = create_category()
    with pytest.raises(IntegrityError), db.session.begin_nested():
        db.session.add(
            CategoryMapping(
                scope=scope,
                scope_id=scope_id,
                source_label_normalised="metro",
                is_ignored=ignored,
                category_id=category.id if has_category else None,
            )
        )
        db.session.flush()


def test_ignored_mapping_and_category_deletion_policy(
    integration_app: object, clean_database: None
) -> None:
    category = create_category()
    db.session.add(
        CategoryMapping(scope="global", source_label_normalised="ignored", is_ignored=True)
    )
    db.session.add(
        CategoryMapping(scope="global", source_label_normalised="metro", category=category)
    )
    db.session.flush()
    with pytest.raises(IntegrityError), db.session.begin_nested():
        db.session.execute(db.delete(Category).where(Category.id == category.id))


def test_review_open_uniqueness_allows_history(
    integration_app: object, clean_database: None
) -> None:
    for status in ("resolved", "dismissed", "open"):
        db.session.add(
            ReviewItem(
                type="article_flag",
                entity_type="article",
                entity_id=1,
                reason="Review",
                status=status,
            )
        )
    db.session.flush()
    with pytest.raises(IntegrityError), db.session.begin_nested():
        db.session.add(
            ReviewItem(
                type="article_flag",
                entity_type="article",
                entity_id=1,
                reason="Duplicate open review",
            )
        )
        db.session.flush()
    assert db.session.execute(db.select(db.func.count(ReviewItem.id))).scalar_one() == 3


@pytest.mark.parametrize(
    "field,value", [("status", "invalid"), ("type", "invalid"), ("entity_id", 0), ("priority", -1)]
)
def test_review_integrity(
    integration_app: object, clean_database: None, field: str, value: object
) -> None:
    values = dict(type="article_flag", entity_type="article", entity_id=1, reason="Review")
    values[field] = value
    with pytest.raises(IntegrityError), db.session.begin_nested():
        db.session.add(ReviewItem(**values))
        db.session.flush()


def test_observation_replay_day_boundary_and_feed_cascade(
    integration_app: object, clean_database: None
) -> None:
    feed = create_feed()
    today = date(2026, 11, 5)

    def observation(day: date) -> UnmappedLabelObservation:
        return UnmappedLabelObservation(
            feed_id=feed.id,
            source_label_normalised="metro",
            article_url_hash="a" * 64,
            observed_day=day,
            sample_title="A title",
        )

    db.session.add(observation(today))
    db.session.flush()
    with pytest.raises(IntegrityError), db.session.begin_nested():
        db.session.add(observation(today))
        db.session.flush()
    db.session.add(observation(today + timedelta(days=1)))
    db.session.flush()
    assert (
        db.session.execute(db.select(db.func.count(UnmappedLabelObservation.id))).scalar_one() == 2
    )
    db.session.delete(feed)
    db.session.flush()
    assert (
        db.session.execute(db.select(db.func.count(UnmappedLabelObservation.id))).scalar_one() == 0
    )
