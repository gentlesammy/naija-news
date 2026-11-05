"""Stage 5 classification, with fixture adapters and no database/network calls."""

from dataclasses import replace
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

import pytest
from flask import Flask

from app.core.entries import CategoryAssignment, TagAssignment
from app.ingestion import classifier
from app.ingestion.stages.parse import parse_source
from app.ingestion.stages.validate import ValidatedEntry, validate_entry
from app.models.publishers import Publisher
from app.services import tags
from app.services.categories import CategoryRule, select_categories

TITLE = "President Bola Tinubu meets CBN governor in Abuja"


def test_classification_is_source_independent_and_does_not_change_input(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        classifier,
        "resolve_categories",
        partial(
            select_categories,
            categories=(CategoryRule(1, "top-stories"), CategoryRule(2, "politics")),
            mappings=(),
        ),
    )
    monkeypatch.setattr(tags, "_read_dictionary_version", lambda: None)
    monkeypatch.setattr(
        tags,
        "_load_aliases",
        lambda: (
            tags.AliasRule(10, "tinubu"),
            tags.AliasRule(11, "cbn", True),
            tags.AliasRule(12, "abuja"),
        ),
    )
    fixture_dir = Path(__file__).resolve().parents[2] / "fixtures" / "feeds"
    publisher = Publisher(
        slug="test",
        name="Test",
        website_url="https://punchng.com",
        allowed_domains=["punchng.com", "thecable.ng"],
    )
    results = []
    with app.app_context():
        for source, name in (("rss", "rss_sample.xml"), ("news_sitemap", "news_sitemap.xml")):
            raw = parse_source(source, (fixture_dir / name).read_bytes())[0]
            raw = replace(raw, title=TITLE, summary=None, feed_categories=[])
            entry = validate_entry(raw, publisher, fetched_at=datetime(2026, 11, 5, tzinfo=UTC))
            assert isinstance(entry, ValidatedEntry)
            original_flags = list(entry.flags)
            result = classifier.classify_entry(
                entry,
                feed_id=1,
                publisher_id=1,
                default_category_id=2,
                existing_tags=(TagAssignment(10, "manual"),),
            )
            assert entry.flags == original_flags
            assert entry.feed_categories == []
            assert result.categories == (CategoryAssignment(2, "feed"),)
            assert result.tags == (
                TagAssignment(10, "manual"),
                TagAssignment(11, "alias_match"),
                TagAssignment(12, "alias_match"),
            )
            results.append(result)
    assert results[0] == results[1]
