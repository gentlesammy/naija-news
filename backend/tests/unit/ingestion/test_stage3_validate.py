"""Unit tests for Stage 3: Normalise URL and validate fields."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.ingestion.sources.base import RawEntry
from app.ingestion.stages.validate import (
    Rejection,
    ValidatedEntry,
    is_domain_allowed,
    normalise_title,
    validate_entry,
)
from app.models.publishers import Publisher


def test_is_domain_allowed() -> None:
    allowed = ["punchng.com", "vanguardngr.com"]

    assert is_domain_allowed("punchng.com", allowed) is True
    assert is_domain_allowed("www.punchng.com", allowed) is True
    assert is_domain_allowed("politics.punchng.com", allowed) is True
    assert is_domain_allowed("mobile.vanguardngr.com", allowed) is True

    assert is_domain_allowed("evilpunchng.com", allowed) is False
    assert is_domain_allowed("punchng.com.evil.com", allowed) is False
    assert is_domain_allowed("other.com", allowed) is False


def test_normalise_title() -> None:
    raw = "Breaking: President Tinubu meets CBN Governor in Abuja!"
    assert normalise_title(raw) == "breaking president tinubu meets cbn governor in abuja"


def test_validate_entry_success() -> None:
    pub = Publisher(
        slug="punch",
        name="Punch",
        website_url="https://punchng.com",
        allowed_domains=["punchng.com"],
    )
    now = datetime(2026, 11, 3, 12, 0, tzinfo=UTC)
    raw = RawEntry(
        title="Tinubu presents 2027 budget proposal to National Assembly",
        link="https://www.punchng.com/politics/budget-2027/?utm_source=twitter#comments",
        guid="punch-9988",
        summary="<p>President Bola Tinubu laid the budget proposal on Tuesday.</p>",
        published_at="Tue, 03 Nov 2026 10:00:00 +0100",
        author="John Reporter",
        image_candidates=["https://punchng.com/images/budget.jpg"],
    )

    result = validate_entry(raw, publisher=pub, fetched_at=now)

    assert isinstance(result, ValidatedEntry)
    assert result.canonical_url == "https://punchng.com/politics/budget-2027"
    assert result.title == "Tinubu presents 2027 budget proposal to National Assembly"
    assert result.summary == "President Bola Tinubu laid the budget proposal on Tuesday."
    assert result.author == "John Reporter"
    assert result.image_url == "https://punchng.com/images/budget.jpg"
    assert len(result.url_hash) == 64
    assert len(result.content_hash) == 64


def test_validate_entry_rejects_missing_title() -> None:
    pub = Publisher(slug="p", name="P", website_url="https://p.com", allowed_domains=["p.com"])
    raw = RawEntry(title="", link="https://p.com/1")

    res = validate_entry(raw, publisher=pub)
    assert isinstance(res, Rejection)
    assert res.reason == "title_missing"


def test_validate_entry_rejects_short_or_long_title() -> None:
    pub = Publisher(slug="p", name="P", website_url="https://p.com", allowed_domains=["p.com"])
    raw_short = RawEntry(title="Short", link="https://p.com/1")
    raw_long = RawEntry(title="A" * 501, link="https://p.com/1")

    res_short = validate_entry(raw_short, publisher=pub)
    assert isinstance(res_short, Rejection)
    assert res_short.reason == "title_length"

    res_long = validate_entry(raw_long, publisher=pub)
    assert isinstance(res_long, Rejection)
    assert res_long.reason == "title_length"


def test_validate_entry_rejects_domain_not_allowed() -> None:
    pub = Publisher(
        slug="punch",
        name="Punch",
        website_url="https://punchng.com",
        allowed_domains=["punchng.com"],
    )
    raw = RawEntry(
        title="Legitimate looking news headline about Nigeria",
        link="https://malicious-external-site.com/phishing-article",
    )

    res = validate_entry(raw, publisher=pub)
    assert isinstance(res, Rejection)
    assert res.reason == "domain_not_allowed"


def test_validate_entry_rejects_too_old() -> None:
    pub = Publisher(slug="p", name="P", website_url="https://p.com", allowed_domains=["p.com"])
    now = datetime(2026, 11, 10, 12, 0, tzinfo=UTC)
    old_date = now - timedelta(days=8)

    raw = RawEntry(
        title="Archived old story from past events",
        link="https://p.com/old-story",
        published_at=old_date.isoformat(),
    )

    res = validate_entry(raw, publisher=pub, fetched_at=now)
    assert isinstance(res, Rejection)
    assert res.reason == "too_old"


def test_validate_entry_detects_soft_flags() -> None:
    pub = Publisher(slug="p", name="P", website_url="https://p.com", allowed_domains=["p.com"])
    now = datetime(2026, 11, 3, 12, 0, tzinfo=UTC)

    # Sponsored suspect flag
    raw_sponsored = RawEntry(
        title="Special advertorial showcasing leading bank services",
        link="https://p.com/sponsored-bank",
        published_at=now.isoformat(),
    )
    res_spon = validate_entry(raw_sponsored, publisher=pub, fetched_at=now)
    assert isinstance(res_spon, ValidatedEntry)
    assert "sponsored_suspect" in res_spon.flags

    # Spam suspect flag (all-caps title)
    raw_spam = RawEntry(
        title="BREAKING SHOCKING REVELATION ABOUT GOLD PRICES TODAY",
        link="https://p.com/spam-post",
        published_at=now.isoformat(),
    )
    res_spam = validate_entry(raw_spam, publisher=pub, fetched_at=now)
    assert isinstance(res_spam, ValidatedEntry)
    assert "spam_suspect" in res_spam.flags
