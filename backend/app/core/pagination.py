"""Bounded signed cursor values; services own queries and snapshot storage."""

import base64
import binascii
import hashlib
import hmac
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.errors import InvalidCursor

MAX_CURSOR_LENGTH = 4096
MAX_ID = 2**63 - 1
_TOKEN = re.compile(r"[A-Za-z0-9_-]+\.[0-9a-f]{64}\Z")
_NAME = re.compile(r"[a-z][a-z0-9_.:-]{0,99}\Z")


@dataclass(frozen=True)
class Cursor:
    position: tuple[str | int, ...]
    expires_at: datetime
    snapshot_id: str | None = None
    watermark: int | None = None
    generation: str | None = None


def validate_cursor_token(value: str) -> None:
    if len(value) > MAX_CURSOR_LENGTH or not _TOKEN.fullmatch(value):
        raise InvalidCursor("Malformed cursor.")


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Cursor times must be timezone-aware")
    return value.astimezone(UTC)


def cursor_binding(endpoint: str, sort: str, filters: Mapping[str, str]) -> str:
    if not _NAME.fullmatch(endpoint) or not _NAME.fullmatch(sort):
        raise ValueError("Invalid cursor endpoint/sort")
    if len(filters) > 20 or any(
        not isinstance(k, str) or not isinstance(v, str) or len(k) > 100 or len(v) > 500
        for k, v in filters.items()
    ):
        raise ValueError("Invalid cursor filters")
    return hashlib.sha256(
        json.dumps([endpoint, sort, dict(filters)], sort_keys=True).encode()
    ).hexdigest()


def _positive(value: object) -> bool:
    return type(value) is int and 1 <= value <= MAX_ID


def _position(
    sort: str, values: object, snapshot: object, name_max: int = 200
) -> tuple[str | int, ...]:
    if not isinstance(values, list) or not 1 <= len(values) <= 3:
        raise ValueError("Invalid cursor position")
    if snapshot is not None and (
        not isinstance(snapshot, str) or re.fullmatch(r"[0-9a-f]{32}", snapshot) is None
    ):
        raise ValueError("Invalid snapshot identity")
    if sort == "published_desc":
        if len(values) != 2 or not isinstance(values[0], str) or not _positive(values[1]):
            raise ValueError("Invalid chronological position")
        stamp = datetime.fromisoformat(values[0])
        offset = stamp.utcoffset()
        if offset is None or offset.total_seconds() != 0:
            raise ValueError("Cursor publication timestamp must be UTC")
    elif sort == "category_order":
        if (
            len(values) != 3
            or type(values[0]) is not int
            or not -(2**31) <= values[0] < 2**31
            or not isinstance(values[1], str)
            or not 1 <= len(values[1]) <= 100
            or not _positive(values[2])
        ):
            raise ValueError("Invalid category position")
    elif sort == "name_asc":
        if (
            len(values) != 3
            or not isinstance(values[0], str)
            or not 1 <= len(values[0]) <= name_max
            or not isinstance(values[1], str)
            or not 1 <= len(values[1]) <= 100
            or not _positive(values[2])
        ):
            raise ValueError("Invalid name position")
    elif sort == "snapshot_order":
        if len(values) != 1 or not _positive(values[0]) or snapshot is None:
            raise ValueError("A ranked cursor requires a snapshot and positive ordinal")
    else:
        raise ValueError("Unsupported cursor sort")
    return tuple(values)


def _sign(encoded: str, secret: str, version: int = 1) -> str:
    if not secret:
        raise ValueError("A cursor signing secret is required")
    return hmac.new(
        secret.encode(), f"naijanews.cursor.v{version}.".encode() + encoded.encode(), hashlib.sha256
    ).hexdigest()


def encode_cursor(
    cursor: Cursor,
    *,
    endpoint: str,
    sort: str,
    filters: Mapping[str, str],
    secret: str,
    now: datetime,
    version: int = 1,
) -> str:
    """Issue a continuation for canonical filters; callers choose its future expiry."""
    if version not in (1, 2):
        raise ValueError("Unsupported cursor version")
    if version == 2:
        _v2_boundary(sort, cursor.watermark, cursor.generation, cursor.snapshot_id)
    position = _position(
        sort, list(cursor.position), cursor.snapshot_id, 400 if version == 2 else 200
    )
    expires = int(_utc(cursor.expires_at).timestamp())
    if expires <= _utc(now).timestamp():
        raise ValueError("Cursor expiry must be in the future")
    body = {
        "v": version,
        "binding": cursor_binding(endpoint, sort, filters),
        "position": position,
        "expires": expires,
        "snapshot": cursor.snapshot_id,
    }
    if version == 2:
        body.update(watermark=cursor.watermark, generation=cursor.generation)
    encoded = (
        base64.urlsafe_b64encode(json.dumps(body, separators=(",", ":")).encode())
        .decode()
        .rstrip("=")
    )
    token = encoded + "." + _sign(encoded, secret, version)
    validate_cursor_token(token)
    return token


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Repeated cursor member")
        result[key] = value
    return result


def decode_cursor(
    token: str,
    *,
    endpoint: str,
    sort: str,
    filters: Mapping[str, str],
    secret: str,
    now: datetime,
    version: int = 1,
) -> Cursor:
    """Validate an untrusted continuation; snapshot existence remains a service check."""
    validate_cursor_token(token)
    binding = cursor_binding(endpoint, sort, filters)
    encoded, signature = token.split(".")
    if not hmac.compare_digest(signature, _sign(encoded, secret, version)):
        raise InvalidCursor("Invalid cursor signature.")
    try:
        raw = base64.b64decode(encoded + "=" * (-len(encoded) % 4), altchars=b"-_", validate=True)
        if base64.urlsafe_b64encode(raw).decode().rstrip("=") != encoded:
            raise ValueError("Noncanonical encoding")
        body = json.loads(raw, object_pairs_hook=_unique_object)
        if (
            not isinstance(body, dict)
            or set(body)
            != (
                {"v", "binding", "position", "expires", "snapshot"}
                | ({"watermark", "generation"} if version == 2 else set())
            )
            or type(body["v"]) is not int
            or version not in (1, 2)
            or body["v"] != version
            or body["binding"] != binding
            or type(body["expires"]) is not int
        ):
            raise ValueError("Unsupported or mismatched cursor")
        if version == 2:
            _v2_boundary(sort, body["watermark"], body["generation"], body["snapshot"])
        expires = datetime.fromtimestamp(body["expires"], UTC)
        position = _position(sort, body["position"], body["snapshot"], 400 if version == 2 else 200)
        if expires <= _utc(now):
            raise InvalidCursor("Cursor expired; restart pagination.")
        return Cursor(
            position, expires, body["snapshot"], body.get("watermark"), body.get("generation")
        )
    except (ValueError, TypeError, OverflowError, OSError, binascii.Error, RecursionError) as exc:
        raise InvalidCursor("Malformed or mismatched cursor.") from exc


def _v2_boundary(sort: str, watermark: object, generation: object, snapshot: object) -> None:
    if sort == "published_desc":
        if (
            type(watermark) is not int
            or not 0 <= watermark <= MAX_ID
            or not isinstance(generation, str)
            or re.fullmatch(r"[0-9a-f]{32}", generation) is None
            or snapshot is not None
        ):
            raise ValueError("Invalid chronological boundary")
    elif watermark is not None or generation is not None or snapshot is None:
        raise ValueError("A reference continuation requires a snapshot")
