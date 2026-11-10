"""Authenticate the boundary metadata before it can influence a public query."""

import base64
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta

import pytest

from app.core.pagination import MAX_ID, Cursor, decode_cursor, encode_cursor
from app.errors import InvalidCursor

NOW = datetime(2026, 11, 10, tzinfo=UTC)
KEY = "test-only-v2-cursor-signing"
OPTIONS = dict(
    endpoint="v1.articles.list", sort="published_desc", filters={}, secret=KEY, now=NOW, version=2
)


def valid_token():
    return encode_cursor(
        Cursor((NOW.isoformat(), 1), NOW + timedelta(minutes=15), watermark=7, generation="a" * 32),
        **OPTIONS,
    )


def changed_token(**changes):
    encoded = valid_token().split(".")[0]
    body = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
    raw = json.dumps(body | changes).encode()
    encoded = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    signature = hmac.new(
        KEY.encode(), b"naijanews.cursor.v2." + encoded.encode(), hashlib.sha256
    ).hexdigest()
    return encoded + "." + signature


@pytest.mark.parametrize("watermark", [0, 1, MAX_ID])
def test_v2_round_trip_including_empty_and_large_watermarks(watermark):
    value = Cursor(
        (NOW.isoformat(), MAX_ID),
        NOW + timedelta(minutes=15),
        watermark=watermark,
        generation="b" * 32,
    )
    assert decode_cursor(encode_cursor(value, **OPTIONS), **OPTIONS) == value


@pytest.mark.parametrize(
    "change",
    [
        {"watermark": True},
        {"watermark": -1},
        {"watermark": MAX_ID + 1},
        {"watermark": "7"},
        {"generation": "a" * 31},
        {"generation": "A" * 32},
        {"generation": None},
        {"snapshot": "b" * 32},
        {"v": True},
        {"v": 1},
        {"extra": "field"},
        {"position": ["2026-11-10T12:00:00", 1]},
    ],
)
def test_even_correctly_signed_invalid_boundaries_are_rejected(change):
    with pytest.raises(InvalidCursor):
        decode_cursor(changed_token(**change), **OPTIONS)


def test_legacy_cursor_and_wrong_scope_cannot_continue_new_endpoints():
    legacy = encode_cursor(
        Cursor((NOW.isoformat(), 1), NOW + timedelta(minutes=15)), **(OPTIONS | {"version": 1})
    )
    with pytest.raises(InvalidCursor):
        decode_cursor(legacy, **OPTIONS)
    for change in (
        {"endpoint": "v1.tags.list"},
        {"filters": {"category": "politics"}},
        {"now": NOW + timedelta(minutes=15)},
    ):
        with pytest.raises(InvalidCursor):
            decode_cursor(valid_token(), **(OPTIONS | change))


def test_v2_reference_requires_snapshot_and_has_no_article_watermark():
    options = OPTIONS | {"endpoint": "v1.tags.list", "sort": "name_asc"}
    with pytest.raises(ValueError):
        encode_cursor(Cursor(("name", "slug", 1), NOW + timedelta(seconds=60)), **options)
    value = Cursor(("name", "slug", 1), NOW + timedelta(seconds=60), "c" * 32)
    assert decode_cursor(encode_cursor(value, **options), **options) == value
