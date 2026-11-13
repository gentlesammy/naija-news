"""Bounded JSON representations with immutable materialization times and dependencies."""

import hashlib
import json
import math
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from redis.exceptions import RedisError

from app.core.cache import read_versions
from app.core.snapshots import Snapshot, SnapshotChanged, load_snapshot
from app.errors import InvalidCursor
from app.extensions import redis_client

NAMESPACE = "public:responses:v1:"
MAX_BYTES = 4 * 1024 * 1024
_CAPTURE: ContextVar[list[Snapshot] | None] = ContextVar("response_snapshots", default=None)


def now() -> float:
    """One injectable wall clock for cache validity and HTTP age calculations."""
    return datetime.now(UTC).timestamp()


def canonical(value: Any) -> str:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    )


def observe_snapshot(snapshot: Snapshot) -> None:
    captured = _CAPTURE.get()
    if captured is not None:
        captured.append(snapshot)


@contextmanager
def _snapshots() -> Iterator[list[Snapshot]]:
    captured: list[Snapshot] = []
    token = _CAPTURE.set(captured)
    try:
        yield captured
    finally:
        _CAPTURE.reset(token)


@dataclass(frozen=True)
class Representation:
    payload: dict[str, Any]
    identity: str | None = None
    variant: str = ""
    generated_at: float = 0
    expires_at: float = 0
    snapshots: tuple[Snapshot, ...] = ()

    @property
    def reusable(self) -> bool:
        return self.identity is not None and self.generated_at <= now() < self.expires_at


def cache_key(variant: str, identity: str) -> str:
    return NAMESPACE + hashlib.sha256((variant + ":" + identity).encode()).hexdigest()


def _parse(raw: object, variant: str, identity: str) -> Representation | None:
    if not isinstance(raw, str) or len(raw.encode()) > MAX_BYTES:
        return None
    try:
        body = json.loads(raw)
        if not isinstance(body, dict) or set(body) != {
            "v",
            "variant",
            "identity",
            "generated",
            "expires",
            "payload",
            "snapshots",
            "checksum",
        }:
            return None
        if (
            type(body["v"]) is not int
            or body["v"] != 1
            or body["variant"] != variant
            or body["identity"] != identity
            or type(body["generated"]) not in (int, float)
            or type(body["expires"]) not in (int, float)
            or not math.isfinite(body["generated"])
            or not math.isfinite(body["expires"])
            or not 0 < body["expires"] - body["generated"] <= 60
            or not body["generated"] <= now() < body["expires"]
            or not isinstance(body["payload"], dict)
            or set(body["payload"]) != {"data", "meta"}
            or not isinstance(body["snapshots"], list)
            or len(body["snapshots"]) > 2
        ):
            return None
        checksum = body.pop("checksum")
        if checksum != hashlib.sha256(canonical(body).encode()).hexdigest():
            return None
        references = []
        for reference in body["snapshots"]:
            if (
                not isinstance(reference, list)
                or len(reference) != 2
                or any(not isinstance(v, str) for v in reference)
            ):
                return None
            snapshot = load_snapshot(
                reference[0], reference[1], now=datetime.fromtimestamp(now(), UTC)
            )
            if body["expires"] > snapshot.expires_at.timestamp():
                return None
            references.append(snapshot)
        return Representation(
            body["payload"],
            identity,
            variant,
            body["generated"],
            body["expires"],
            tuple(references),
        )
    except (ValueError, TypeError, KeyError, OverflowError, RecursionError, InvalidCursor):
        return None


def read_representation(
    *,
    variant: Mapping[str, Any],
    scopes: Sequence[str],
    load: Callable[[], dict[str, Any]],
    validate: Callable[[dict[str, Any]], object],
    deadline: float | None = None,
    time_varying: bool = False,
) -> Representation:
    """Never publish old data under a newer identity; failures use a fresh no-store read."""
    variant_id = hashlib.sha256(canonical(variant).encode()).hexdigest()
    for _ in range(2):
        try:
            before = read_versions(scopes).identity
            key = cache_key(variant_id, before)
            cached = _parse(redis_client.client.get(key), variant_id, before)
            if cached is not None:
                try:
                    validate(cached.payload)
                except (ValueError, TypeError, KeyError):
                    cached = None
            if cached is not None:
                if read_versions(scopes).identity == before and cached.reusable:
                    return cached
                continue
        except (RedisError, UnicodeError):
            return Representation(load())
        born = now()
        try:
            with _snapshots() as references:
                payload = load()
        except SnapshotChanged:
            # Inner SQL retries could preserve a repeatable-read snapshot and
            # publish its old positions under a newly observed Redis identity.
            # The service materializer owns the transaction restart, not core.
            continue
        expires = min(born + 60, deadline if deadline is not None else born + 60)
        if time_varying:
            expires = min(expires, (math.floor(born / 5) + 1) * 5)
        expires = (
            min(expires, *(s.expires_at.timestamp() for s in references)) if references else expires
        )
        representation = Representation(payload, before, variant_id, born, expires)
        try:
            if read_versions(scopes).identity != before:
                continue
            if not representation.reusable:
                return Representation(payload)
            body = {
                "v": 1,
                "variant": variant_id,
                "identity": before,
                "generated": born,
                "expires": expires,
                "payload": payload,
                "snapshots": [[s.id, s.binding] for s in references],
            }
            body["checksum"] = hashlib.sha256(canonical(body).encode()).hexdigest()
            encoded = canonical(body)
            ttl_ms = math.floor((expires - now()) * 1000)
            if len(encoded.encode()) > MAX_BYTES or ttl_ms <= 0:
                return Representation(payload)
            if not redis_client.client.set(key, encoded, px=ttl_ms):
                return Representation(payload)
            return representation
        except (RedisError, UnicodeError):
            return Representation(payload)
    return Representation(load())
