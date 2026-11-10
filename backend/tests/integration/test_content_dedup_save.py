"""Locked Level 3 rechecks preserve boundaries and cause no duplicate side effects."""

from dataclasses import replace
from datetime import timedelta

import pytest
from flask import Flask
from sqlalchemy import func, select

from app.core.entries import CategoryAssignment, ClassificationResult
from app.extensions import db
from app.models.articles import Article, ArticleCategory, ArticleFlag
from app.models.categories import UnmappedLabelObservation
from app.models.media import Image
from app.models.reviews import ReviewItem
from app.models.stories import StoryCluster
from app.services.articles import find_duplicate, save_article
from tests.factories import create_category, create_feed, create_publisher
from tests.integration.test_save import _make_entry

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "hours,duplicate", [(-73, False), (-72, True), (0, True), (72, True), (73, False)]
)
def test_locked_content_window_matches_stage4(
    integration_app: Flask, clean_database: None, hours: int, duplicate: bool
) -> None:
    feed = create_feed()
    db.session.commit()
    first = _make_entry("https://example.com/original")
    assert save_article(first, feed).saved
    other = replace(
        _make_entry("https://example.com/other"),
        published_at=first.published_at + timedelta(hours=hours),
    )
    assert find_duplicate(other, feed).is_duplicate is duplicate
    assert save_article(other, feed).saved is not duplicate


@pytest.mark.parametrize(
    "title,different_publisher",
    [
        ("Short title", False),
        ("breaking news", False),
        ("This headline contains at least four words", True),
    ],
)
def test_locked_content_exclusions(
    integration_app: Flask, clean_database: None, title: str, different_publisher: bool
) -> None:
    publisher = create_publisher()
    first_feed = create_feed(publisher=publisher)
    other_feed = create_feed(publisher=create_publisher() if different_publisher else publisher)
    db.session.commit()
    assert save_article(_make_entry("https://example.com/original", title=title), first_feed).saved
    value = _make_entry("https://example.com/other", title=title)
    assert not find_duplicate(value, other_feed).is_duplicate
    assert save_article(value, other_feed).saved


def test_content_skip_does_not_merge_or_create_auxiliary_rows(
    integration_app: Flask, clean_database: None
) -> None:
    old = create_category(slug="original")
    new = create_category(slug="other")
    feed = create_feed(default_category=old)
    other = create_feed(publisher=feed.publisher, default_category=new)
    db.session.commit()
    first = save_article(_make_entry("https://example.com/original"), feed)
    assert first.article is not None
    original_id = first.article.id
    models = (
        Article,
        StoryCluster,
        ArticleCategory,
        ArticleFlag,
        Image,
        ReviewItem,
        UnmappedLabelObservation,
    )
    before = [db.session.scalar(select(func.count()).select_from(model)) for model in models]
    registered: list[set[str]] = []
    value = _make_entry(
        "https://example.com/copy",
        image_url="https://example.com/image.jpg",
        flags=["spam_suspect"],
    )
    result = save_article(
        value,
        other,
        classification=ClassificationResult(
            categories=(CategoryAssignment(new.id, "feed"),), unmapped_labels=("novel",)
        ),
        register_refresh=registered.append,
    )
    assert not result.saved and not result.metadata_updated
    assert result.article is not None and result.article.id == original_id
    assert before == [
        db.session.scalar(select(func.count()).select_from(model)) for model in models
    ]
    assert registered == []
