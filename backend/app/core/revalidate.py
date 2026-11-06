"""Exact-byte HMAC sender protocol. The Next.js receiver belongs to Phase 7."""

import hashlib
import hmac
import json
import time
from collections.abc import Iterable
from dataclasses import dataclass

from flask import current_app

from app.core.cache import normalise_scopes
from app.core.security import post_internal_revalidation

MAX_TAGS = 100


def normalise_tags(tags: Iterable[str]) -> tuple[str, ...]:
    selected = tuple(sorted(set(tags)))
    for tag in selected:
        if tag != "articles":
            normalise_scopes([tag])
            if tag in {"global", "tag_dictionary"}:
                raise ValueError("Invalid frontend revalidation tag")
    return selected


@dataclass(frozen=True)
class SignedRevalidation:
    body: bytes
    timestamp: str
    signature: str


def sign_revalidation(tags: Iterable[str], *, timestamp: int | None = None) -> SignedRevalidation:
    selected = normalise_tags(tags)
    if not selected or len(selected) > MAX_TAGS:
        raise ValueError("Revalidation requires 1 to 100 unique tags")
    secret = current_app.config["REVALIDATION_SECRET"]
    if not isinstance(secret, str) or len(secret) < 32 or secret.startswith("change-me"):
        raise ValueError("Revalidation signing secret is not configured")
    stamp = str(int(time.time()) if timestamp is None else timestamp)
    if not stamp.isascii() or not stamp.isdigit():
        raise ValueError("Revalidation timestamps must be nonnegative Unix seconds")
    body = json.dumps({"tags": selected}, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    digest = hmac.new(
        secret.encode("utf-8"), stamp.encode("ascii") + b"." + body, hashlib.sha256
    ).hexdigest()
    return SignedRevalidation(body, stamp, "sha256=" + digest)


def send_revalidation(tags: Iterable[str]) -> bool:
    if not current_app.config["REVALIDATION_ENABLED"]:
        return False
    request = sign_revalidation(tags)
    return post_internal_revalidation(
        request.body, timestamp=request.timestamp, signature=request.signature
    )
