"""Issue the opaque polling baseline paired with an article traversal."""

import base64
import hashlib
import hmac
import json
from datetime import datetime

from app.core.pagination import MAX_ID, validate_cursor_token


def encode_update_version(
    generation: str, sequence: int, *, expires_at: datetime, secret: str
) -> str:
    if not secret or type(sequence) is not int or not 0 <= sequence <= MAX_ID:
        raise ValueError("Invalid polling baseline")
    if expires_at.utcoffset() is None:
        raise ValueError("Polling expiry must be aware")
    from uuid import UUID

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
