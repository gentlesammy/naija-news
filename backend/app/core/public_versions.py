"""Issue the opaque polling baseline paired with an article traversal."""

import base64
import binascii
import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from app.core.pagination import MAX_ID, validate_cursor_token
from app.errors import InvalidCursor, InvalidUpdateVersion


def encode_update_version(
    generation: str, sequence: int, *, expires_at: datetime, secret: str
) -> str:
    if not secret or type(sequence) is not int or not 0 <= sequence <= MAX_ID:
        raise ValueError("Invalid polling baseline")
    if expires_at.utcoffset() is None:
        raise ValueError("Polling expiry must be aware")
    if UUID(hex=generation).hex != generation:
        raise ValueError("Invalid database generation")
    body = {
        "v": 1,
        "generation": generation,
        "sequence": sequence,
        "expires": int(expires_at.timestamp()),
    }
    encoded = (
        base64.urlsafe_b64encode(json.dumps(body, separators=(",", ":")).encode())
        .decode()
        .rstrip("=")
    )
    signature = hmac.new(
        secret.encode(), b"naijanews.updates.v1." + encoded.encode(), hashlib.sha256
    ).hexdigest()
    token = encoded + "." + signature
    validate_cursor_token(token)
    return token


@dataclass(frozen=True)
class UpdateVersion:
    generation: str
    sequence: int
    expires_at: datetime


def _unique_members(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Repeated update version member")
        result[key] = value
    return result


def decode_update_version(token: str, *, secret: str, now: datetime) -> UpdateVersion:
    """Authenticate before parsing; expiry/reset requires an explicit new baseline."""
    if not secret or now.utcoffset() is None:
        raise ValueError("Update decoding needs a signing key and an aware clock")
    try:
        validate_cursor_token(token)
        encoded, signature = token.split(".")
        expected = hmac.new(
            secret.encode(), b"naijanews.updates.v1." + encoded.encode(), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError("Signature mismatch")
        raw = base64.b64decode(encoded + "=" * (-len(encoded) % 4), altchars=b"-_", validate=True)
        if base64.urlsafe_b64encode(raw).decode().rstrip("=") != encoded:
            raise ValueError("Noncanonical update version")
        body = json.loads(raw, object_pairs_hook=_unique_members)
        if (
            not isinstance(body, dict)
            or set(body) != {"v", "generation", "sequence", "expires"}
            or type(body["v"]) is not int
            or body["v"] != 1
            or not isinstance(body["generation"], str)
            or UUID(hex=body["generation"]).hex != body["generation"]
            or type(body["sequence"]) is not int
            or not 0 <= body["sequence"] <= MAX_ID
            or type(body["expires"]) is not int
        ):
            raise ValueError("Invalid update version payload")
        expires = datetime.fromtimestamp(body["expires"], UTC)
        if expires <= now:
            raise ValueError("Expired update version")
        return UpdateVersion(body["generation"], body["sequence"], expires)
    except (
        InvalidCursor,
        ValueError,
        TypeError,
        OverflowError,
        OSError,
        binascii.Error,
        RecursionError,
    ) as exc:
        raise InvalidUpdateVersion(
            "Update version invalid or expired; restart with since=initial."
        ) from exc
