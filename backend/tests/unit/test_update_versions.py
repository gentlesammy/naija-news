"""Polling tokens authenticate their exact version/generation/boundary/expiry."""

import base64
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta

import pytest

from app.core.pagination import MAX_ID
from app.core.public_versions import decode_update_version, encode_update_version
from app.errors import InvalidUpdateVersion

NOW = datetime(2026, 11, 10, tzinfo=UTC)
KEY = "test-only-polling-fixture"
GENERATION = "a" * 32


def sign(raw):
    encoded = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    return (
        encoded
        + "."
        + hmac.new(
            KEY.encode(), b"naijanews.updates.v1." + encoded.encode(), hashlib.sha256
        ).hexdigest()
    )


@pytest.mark.parametrize("sequence", [0, 1, MAX_ID])
def test_polling_boundary_round_trip(sequence):
    expiry = NOW + timedelta(hours=24)
    token = encode_update_version(GENERATION, sequence, expires_at=expiry, secret=KEY)
    value = decode_update_version(token, secret=KEY, now=NOW)
    assert (value.generation, value.sequence, value.expires_at) == (GENERATION, sequence, expiry)
    with pytest.raises(InvalidUpdateVersion):
        decode_update_version(token, secret=KEY, now=expiry)


@pytest.mark.parametrize(
    "changes",
    [
        {"v": 2},
        {"v": True},
        {"generation": "A" * 32},
        {"generation": None},
        {"generation": "a" * 31},
        {"sequence": -1},
        {"sequence": MAX_ID + 1},
        {"sequence": True},
        {"sequence": "1"},
        {"expires": True},
        {"expires": 10**100},
        {"extra": "field"},
    ],
)
def test_signed_but_invalid_payload(changes):
    body = {
        "v": 1,
        "generation": GENERATION,
        "sequence": 1,
        "expires": int((NOW + timedelta(hours=24)).timestamp()),
    }
    with pytest.raises(InvalidUpdateVersion):
        decode_update_version(sign(json.dumps(body | changes).encode()), secret=KEY, now=NOW)


@pytest.mark.parametrize("token", ["", "initial", "not-a-token", "x" * 4097, "a." + "0" * 64])
def test_invalid_wire_values(token):
    with pytest.raises(InvalidUpdateVersion):
        decode_update_version(token, secret=KEY, now=NOW)


@pytest.mark.parametrize("raw", [b"[]", b"null", b'{"v":1,"v":1}', b"{", b"\xff"])
def test_duplicate_members_and_non_objects(raw):
    with pytest.raises(InvalidUpdateVersion):
        decode_update_version(sign(raw), secret=KEY, now=NOW)


def test_signature_domain_and_wrong_key():
    token = encode_update_version(GENERATION, 1, expires_at=NOW + timedelta(hours=24), secret=KEY)
    with pytest.raises(InvalidUpdateVersion):
        decode_update_version(token, secret=KEY + "different", now=NOW)
    encoded = token.split(".")[0]
    signature = hmac.new(
        KEY.encode(), b"naijanews.cursor.v2." + encoded.encode(), hashlib.sha256
    ).hexdigest()
    with pytest.raises(InvalidUpdateVersion):
        decode_update_version(encoded + "." + signature, secret=KEY, now=NOW)
