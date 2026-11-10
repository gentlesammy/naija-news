"""Untrusted continuation tokens must not change a read's scope or ordering."""

import base64
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta

import pytest

from app.core.pagination import MAX_CURSOR_LENGTH, MAX_ID, Cursor, decode_cursor, encode_cursor
from app.errors import InvalidCursor

NOW = datetime(2026, 11, 9, 12, tzinfo=UTC)
SECRET = "test-only-cursor-key"  # noqa: S105 - fixed signing fixture, never a credential.
OPTIONS = dict(endpoint="articles.list", sort="published_desc", filters={}, secret=SECRET, now=NOW)


def token(**options):
    return encode_cursor(
        Cursor((NOW.isoformat(), 42), NOW + timedelta(minutes=5)), **(OPTIONS | options)
    )


def rewrite(value, **changes):
    encoded = value.split(".")[0]
    body = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
    return sign(json.dumps(body | changes).encode())


def sign(raw):
    encoded = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    signature = hmac.new(
        SECRET.encode(), b"naijanews.cursor.v1." + encoded.encode(), hashlib.sha256
    ).hexdigest()
    return encoded + "." + signature


@pytest.mark.parametrize(
    "sort,position,snapshot",
    [
        ("published_desc", (NOW.isoformat(), MAX_ID), None),
        ("category_order", (-10, "politics", 3), None),
        ("name_asc", ("A" * 200, "publisher", 7), None),
        ("snapshot_order", (21,), "a" * 32),
    ],
)
def test_round_trip(sort, position, snapshot):
    cursor = Cursor(position, NOW + timedelta(minutes=5), snapshot)
    options = OPTIONS | {"sort": sort, "filters": {"tag": "abuja", "category": "politics"}}
    encoded = encode_cursor(cursor, **options)
    assert len(encoded) <= MAX_CURSOR_LENGTH
    assert decode_cursor(encoded, **options) == cursor
    assert (
        decode_cursor(encoded, **(options | {"filters": {"category": "politics", "tag": "abuja"}}))
        == cursor
    )


@pytest.mark.parametrize(
    "change",
    [
        {"endpoint": "stories.list"},
        {"sort": "name_asc"},
        {"filters": {"category": "politics"}},
        {"secret": "different-key"},
    ],
)
def test_cursor_cannot_be_reused_for_another_read(change):
    with pytest.raises(InvalidCursor):
        decode_cursor(token(), **(OPTIONS | change))


@pytest.mark.parametrize(
    "value", ["", "plain-text", "x" * 4097, "abc." + "0" * 64, "a.b.c", "é." + "0" * 64]
)
def test_malformed_or_oversized_tokens(value):
    with pytest.raises(InvalidCursor):
        decode_cursor(value, **OPTIONS)


@pytest.mark.parametrize(
    "change",
    [
        {"v": 2},
        {"v": True},
        {"expires": True},
        {"expires": 10**100},
        {"unexpected": "field"},
        {"snapshot": "not-a-snapshot"},
        {"position": []},
        {"position": [NOW.isoformat(), True]},
        {"position": [NOW.isoformat(), 0]},
        {"position": [NOW.isoformat(), MAX_ID + 1]},
        {"position": [NOW.isoformat(), "42"]},
        {"position": ["2026-11-09T12:00:00", 42]},
        {"position": ["2026-11-09T12:00:00+01:00", 42]},
        {"position": ["not-a-timestamp", 42]},
    ],
)
def test_signed_but_invalid_payloads_are_rejected(change):
    with pytest.raises(InvalidCursor):
        decode_cursor(rewrite(token(), **change), **OPTIONS)


def test_payload_tampering_without_resigning_is_rejected():
    original = token()
    changed = rewrite(original, position=[NOW.isoformat(), 99])
    with pytest.raises(InvalidCursor):
        decode_cursor(changed.split(".")[0] + "." + original.split(".")[1], **OPTIONS)


@pytest.mark.parametrize("raw", [b"[]", b"null", b"{", b'{"v":1,"v":1}', b"\xff"])
def test_invalid_json_and_duplicate_members_are_rejected(raw):
    with pytest.raises(InvalidCursor):
        decode_cursor(sign(raw), **OPTIONS)


@pytest.mark.parametrize(
    "sort,position,snapshot",
    [
        ("published_desc", (NOW.isoformat(), 1), None),
        ("snapshot_order", (21,), "a" * 32),
    ],
)
def test_expiry_at_exact_boundary_requires_restart(sort, position, snapshot):
    options = OPTIONS | {"sort": sort}
    expiry = NOW + timedelta(seconds=1)
    encoded = encode_cursor(Cursor(position, expiry, snapshot), **options)
    with pytest.raises(InvalidCursor, match="restart pagination"):
        decode_cursor(encoded, **(options | {"now": expiry}))


@pytest.mark.parametrize(
    "sort,position,snapshot",
    [
        ("snapshot_order", (1,), None),
        ("snapshot_order", (0,), "a" * 32),
        ("category_order", (2**31, "news", 1), None),
        ("name_asc", ("a" * 201, "news", 1), None),
        ("unknown", (1,), None),
    ],
)
def test_invalid_encoder_positions_fail_before_emission(sort, position, snapshot):
    with pytest.raises(ValueError):
        encode_cursor(
            Cursor(position, NOW + timedelta(seconds=60), snapshot), **(OPTIONS | {"sort": sort})
        )


def test_encoder_requires_aware_future_expiry_and_secret():
    for expiry in (NOW, NOW.replace(tzinfo=None)):
        with pytest.raises(ValueError):
            encode_cursor(Cursor((NOW.isoformat(), 1), expiry), **OPTIONS)
    with pytest.raises(ValueError):
        token(secret="")
