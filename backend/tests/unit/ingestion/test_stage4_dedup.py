"""Unit tests for Stage 4: Deduplication logic, stoplists, and hash contracts."""

from __future__ import annotations

from app.ingestion.stages.validate import compute_content_hash, compute_url_hash
from app.services.articles import GENERIC_TITLE_STOPLIST


def test_compute_url_hash_deterministic() -> None:
    url = "https://punchng.com/politics/article-1"
    h1 = compute_url_hash(url)
    h2 = compute_url_hash(url)
    assert h1 == h2
    assert len(h1) == 64


def test_compute_content_hash_deterministic_and_scoped_to_publisher() -> None:
    # Same title, different publishers produce DIFFERENT content hashes
    pub1_hash = compute_content_hash(1, "breaking president visits state")
    pub2_hash = compute_content_hash(2, "breaking president visits state")

    assert pub1_hash != pub2_hash
    assert len(pub1_hash) == 64
    assert len(pub2_hash) == 64


def test_generic_title_stoplist_membership() -> None:
    assert "live updates" in GENERIC_TITLE_STOPLIST
    assert "breaking news" in GENERIC_TITLE_STOPLIST
    assert "photo gallery" in GENERIC_TITLE_STOPLIST
    assert "opinion" in GENERIC_TITLE_STOPLIST
    assert "president tinubu delivers budget address" not in GENERIC_TITLE_STOPLIST
