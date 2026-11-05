"""Unit tests for text, URL, and date normalisation helpers."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.core.text import (
    canonicalise_url,
    clean_html_text,
    is_stale_date,
    normalise_text,
    parse_datetime_wat,
    truncate_on_word_boundary,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  Ọ̀yọ́\tSTATE!\n", "oyo state"),
        ("Bábájídé Sanwo-Olu", "babajide sanwo olu"),
        ("CBN / I.N.E.C.", "cbn i n e c"),
        ("\uff21\uff22\uff35\uff2a\uff21", "abuja"),  # Fullwidth ABUJA compatibility fold.
        ("Lagos_state 2026", "lagos_state 2026"),
        ("---", ""),
    ],
)
def test_normalise_text(raw: str, expected: str) -> None:
    assert normalise_text(raw) == expected
    assert normalise_text(expected) == expected


def test_canonicalise_url_removes_www_and_lowercases_host() -> None:
    url = "HTTPS://WWW.PunchNG.com/News/Headline"
    assert canonicalise_url(url) == "https://punchng.com/News/Headline"


def test_canonicalise_url_removes_fragment() -> None:
    url = "https://thecable.ng/story-title#section-comments"
    assert canonicalise_url(url) == "https://thecable.ng/story-title"


def test_canonicalise_url_strips_tracking_params_and_sorts_remaining() -> None:
    url = (
        "https://vanguardngr.com/article"
        "?utm_source=twitter&z_param=1&utm_medium=social&fbclid=XYZ123&a_param=2&ref=feed"
    )
    expected = "https://vanguardngr.com/article?a_param=2&z_param=1"
    assert canonicalise_url(url) == expected


def test_canonicalise_url_strips_amp_suffixes() -> None:
    assert canonicalise_url("https://punchng.com/politics/amp/") == "https://punchng.com/politics"
    assert canonicalise_url("https://punchng.com/politics/amp") == "https://punchng.com/politics"


def test_canonicalise_url_strips_trailing_slash_except_root() -> None:
    assert (
        canonicalise_url("https://dailytrust.com/news/metro/")
        == "https://dailytrust.com/news/metro"
    )
    assert canonicalise_url("https://dailytrust.com/") == "https://dailytrust.com/"


def test_clean_html_text_strips_tags_and_scripts() -> None:
    raw = (
        "<p>Breaking News: <b>President speaks</b> in Abuja.</p>"
        "<script>alert('xss');</script>"
        "<style>body { color: red; }</style>"
    )
    assert clean_html_text(raw) == "Breaking News: President speaks in Abuja."


def test_clean_html_text_unescapes_entities() -> None:
    raw = "Oil &amp; Gas: Senate &quot;confirms&quot; new director &#8217;s appointment"
    assert (
        clean_html_text(raw) == 'Oil & Gas: Senate "confirms" new director ’s appointment'  # noqa: RUF001
    )


def test_clean_html_text_handles_none_and_empty() -> None:
    assert clean_html_text(None) == ""
    assert clean_html_text("   ") == ""


def test_truncate_on_word_boundary() -> None:
    text = "The quick brown fox jumps over the lazy dog"
    # Cut at 20 chars: "The quick brown fox " -> truncates to "The quick brown fox"
    assert truncate_on_word_boundary(text, 20) == "The quick brown fox"
    # Text shorter than max_length remains untouched
    assert truncate_on_word_boundary(text, 100) == text


def test_parse_datetime_wat_handles_rfc2822() -> None:
    now = datetime(2026, 11, 3, 12, 0, tzinfo=UTC)
    # 10:00:00 +0100 is 09:00:00 UTC
    parsed = parse_datetime_wat("Tue, 03 Nov 2026 10:00:00 +0100", fetched_at=now)
    assert parsed == datetime(2026, 11, 3, 9, 0, tzinfo=UTC)


def test_parse_datetime_wat_defaults_naive_to_wat() -> None:
    now = datetime(2026, 11, 3, 15, 0, tzinfo=UTC)
    # Naive '2026-11-03 12:00:00' assumed WAT (UTC+1) -> 11:00:00 UTC
    parsed = parse_datetime_wat("2026-11-03 12:00:00", fetched_at=now)
    assert parsed == datetime(2026, 11, 3, 11, 0, tzinfo=UTC)


def test_parse_datetime_wat_clamps_future_date() -> None:
    now = datetime(2026, 11, 3, 12, 0, tzinfo=UTC)
    # Date 2 hours in the future
    future_str = "2026-11-03T14:00:00Z"
    parsed = parse_datetime_wat(future_str, fetched_at=now)
    # Must be clamped to fetched_at
    assert parsed == now


def test_parse_datetime_wat_falls_back_on_invalid() -> None:
    now = datetime(2026, 11, 3, 12, 0, tzinfo=UTC)
    assert parse_datetime_wat("not-a-valid-date", fetched_at=now) == now
    assert parse_datetime_wat(None, fetched_at=now) == now


def test_is_stale_date() -> None:
    ref = datetime(2026, 11, 10, 12, 0, tzinfo=UTC)
    fresh_date = ref - timedelta(days=5)
    stale_date = ref - timedelta(days=8)

    assert is_stale_date(fresh_date, reference_time=ref, max_days=7) is False
    assert is_stale_date(stale_date, reference_time=ref, max_days=7) is True
