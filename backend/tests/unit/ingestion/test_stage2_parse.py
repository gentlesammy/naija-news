"""Unit tests for Stage 2: Parse headline, URL, and metadata."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.ingestion.stages.parse import parse_source

_FIXTURES_DIR = Path(__file__).resolve().parent.parent.parent / "fixtures" / "feeds"


def _read_fixture(name: str) -> bytes:
    path = _FIXTURES_DIR / name
    return path.read_bytes()


def test_parse_rss_sample() -> None:
    content = _read_fixture("rss_sample.xml")
    entries = parse_source("rss", content, feed_url="https://punchng.com/rss")

    assert len(entries) == 3

    # Entry 1: media:content
    e1 = entries[0]
    assert e1.title == "Tinubu meets CBN Governor in Abuja over monetary policy"
    assert e1.link == "https://punchng.com/tinubu-meets-cbn-governor-abuja/"
    assert e1.guid == "punch-1001"
    assert "President Bola Tinubu" in (e1.summary or "")
    assert e1.author == "John Doe"
    assert "politics" in [c.lower() for c in e1.feed_categories]
    assert "https://punchng.com/images/tinubu_cbn.jpg" in e1.image_candidates

    # Entry 2: enclosure
    e2 = entries[1]
    assert e2.title == "Super Eagles begin training camp ahead of AFCON qualifier"
    assert e2.link == "https://punchng.com/super-eagles-training-camp/"
    assert "https://punchng.com/images/eagles.jpg" in e2.image_candidates

    # Entry 3: media:thumbnail & img tag
    e3 = entries[2]
    assert e3.title == "Tech summit opens in Lagos showcasing Nigerian AI startups"
    assert "https://punchng.com/images/tech_thumb.png" in e3.image_candidates
    assert "https://punchng.com/images/tech_lagos.png" in e3.image_candidates


def test_parse_atom_sample() -> None:
    content = _read_fixture("atom_sample.xml")
    entries = parse_source("rss", content)

    assert len(entries) == 1
    e = entries[0]
    assert e.title == "Senate confirms three new ministerial nominees"
    assert e.link == "https://premiumtimesng.com/news/senate-confirms-nominees/"
    assert "three nominees" in (e.summary or "")
    assert e.author == "Jane Reporter"
    assert "governance" in [c.lower() for c in e.feed_categories]


def test_parse_malformed_bozo_extracts_entries() -> None:
    content = _read_fixture("malformed_bozo.xml")
    entries = parse_source("rss", content, feed_url="https://example.com/malformed")

    # Fault tolerant: extracts the valid item even with unclosed tags
    assert len(entries) == 1
    assert entries[0].title == "Article with unclosed paragraph tag"
    assert entries[0].link == "https://example.com/article-1"


def test_parse_news_sitemap() -> None:
    content = _read_fixture("news_sitemap.xml")
    entries = parse_source("news_sitemap", content)

    assert len(entries) == 2

    e1 = entries[0]
    assert e1.title == "Tinubu returns to Abuja after two-day state visit"
    assert e1.link == "https://thecable.ng/tinubu-returns-to-abuja-after-state-visit/"
    assert e1.guid == e1.link
    assert e1.author == "TheCable"
    assert e1.published_at == "2026-11-03T11:25:00+01:00"
    assert "https://thecable.ng/wp-content/uploads/tinubu_plane.jpg" in e1.image_candidates

    e2 = entries[1]
    assert e2.title == "Naira gains 1.5% against dollar at official window"
    assert e2.link == "https://thecable.ng/naira-appreciates-at-official-market/"


def test_parse_xxe_attack_does_not_expand() -> None:
    content = _read_fixture("xxe_attack.xml")
    # Feedparser / safe parsing should not expand &xxe; to /etc/passwd contents
    entries = parse_source("rss", content)
    for entry in entries:
        assert "root:" not in (entry.title or "")
        assert "root:" not in (entry.summary or "")


def test_parse_billion_laughs_does_not_crash_or_expand() -> None:
    content = _read_fixture("billion_laughs.xml")
    # Should safely parse without exponential memory explosion or crash
    entries = parse_source("rss", content)
    for entry in entries:
        assert len(entry.title or "") < 1000


def test_parse_unsupported_source_type_raises_value_error() -> None:
    with pytest.raises(ValueError, match="Unsupported source_type 'html_scraper'"):
        parse_source("html_scraper", b"<p>test</p>")
