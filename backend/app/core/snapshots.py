"""Bounded Redis snapshot admission; one hash makes accounting and eviction atomic."""

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from redis.exceptions import RedisError

from app.errors import InvalidCursor, ServiceUnavailable
from app.extensions import redis_client

MAX_SNAPSHOT_ITEMS = 100_000
MAX_SNAPSHOT_BYTES = 8 * 1024 * 1024
SNAPSHOT_KEY = "public:read_snapshots:v1"

# All payloads and their registry/index entries live in ONE eviction unit. No
# orphaned live payloads can outlast a lost accounting counter. HKEYS is bounded
# by 384 fields, never a Redis keyspace scan. Every operation cleans expired data.
_STORE = """
local now=tonumber(redis.call('TIME')[1])
local count=0
local bytes=0
for _,field in ipairs(redis.call('HKEYS',KEYS[1])) do
  if string.sub(field,1,2)=='m:' then
    local id=string.sub(field,3)
    local meta=cjson.decode(redis.call('HGET',KEYS[1],field))
    local size=redis.call('HSTRLEN',KEYS[1],'d:'..id)
    if meta.expires<=now or size==0 then
      redis.call('HDEL',KEYS[1],field,'d:'..id)
      if redis.call('HGET',KEYS[1],'i:'..meta.reuse)==id then
        redis.call('HDEL',KEYS[1],'i:'..meta.reuse)
      end
    else count=count+1; bytes=bytes+size end
  end
end
if ARGV[1]=='get' then
  return redis.call('HGET',KEYS[1],'d:'..ARGV[2])
end
local existing=redis.call('HGET',KEYS[1],'i:'..ARGV[2])
if existing then
  local value=redis.call('HGET',KEYS[1],'d:'..existing)
  if value then return value end
end
if ARGV[1]=='find' then return false end
if count>=128 or bytes+#ARGV[4]>67108864 or #ARGV[4]>8388608 then return 'CAPACITY' end
local payload=cjson.decode(ARGV[4])
if payload.expires<=now or payload.expires>now+60 then return 'EXPIRED' end
redis.call('HSET',KEYS[1],'d:'..ARGV[3],ARGV[4],
  'm:'..ARGV[3],cjson.encode({expires=payload.expires,reuse=ARGV[2]}),
  'i:'..ARGV[2],ARGV[3])
redis.call('EXPIRE',KEYS[1],120)
return ARGV[4]
"""


class SnapshotUnavailable(ServiceUnavailable):
    """Admission/resource failures need a bounded retry, not an empty page."""

    retry_after = 5


class SnapshotChanged(SnapshotUnavailable):
    """The owning public read must restart its entire database transaction."""


@dataclass(frozen=True)
class Snapshot:
    id: str
    binding: str
    expires_at: datetime
    created_at: datetime
    positions: tuple[tuple[str | int, ...], ...]


def _parse(raw: object, binding: str) -> Snapshot:
    if not isinstance(raw, str) or len(raw.encode()) > MAX_SNAPSHOT_BYTES:
        raise ValueError("Invalid snapshot payload")
    body = json.loads(raw)
    if (
        not isinstance(body, dict)
        or set(body) != {"v", "id", "binding", "created", "expires", "positions"}
        or type(body.get("v")) is not int
        or body.get("v") != 1
        or body.get("binding") != binding
        or not isinstance(body.get("id"), str)
        or type(body.get("created")) is not int
        or type(body.get("expires")) is not int
        or not isinstance(body.get("positions"), list)
        or len(body["positions"]) > MAX_SNAPSHOT_ITEMS
    ):
        raise ValueError("Invalid snapshot")
    # UUID parsing also rejects identities that cannot be signed by our codec.
    from uuid import UUID

    if UUID(hex=body["id"]).hex != body["id"]:
        raise ValueError("Invalid snapshot ID")
    if not 0 < body["expires"] - body["created"] <= 60:
        raise ValueError("Invalid snapshot lifetime")
    positions = body["positions"]
    if any(
        not isinstance(p, list)
        or not 1 <= len(p) <= 3
        or type(p[-1]) is not int
        or not 1 <= p[-1] < 2**63
        or any(type(v) not in (str, int) for v in p)
        for p in positions
    ):
        raise ValueError("Invalid snapshot position")
    if len({p[-1] for p in positions}) != len(positions):
        raise ValueError("Repeated snapshot identity")
    return Snapshot(
        body["id"],
        binding,
        datetime.fromtimestamp(body["expires"], UTC),
        datetime.fromtimestamp(body["created"], UTC),
        tuple(tuple(p) for p in positions),
    )


def _call(*args: str) -> Any:
    return redis_client.client.eval(_STORE, 1, SNAPSHOT_KEY, *args)


def find_snapshot(reuse: str, binding: str) -> Snapshot | None:
    try:
        raw = _call("find", reuse)
        return _parse(raw, binding) if raw else None
    except (RedisError, ValueError, TypeError, KeyError, OverflowError, RecursionError) as exc:
        raise SnapshotUnavailable("Snapshot store unavailable.") from exc


def store_snapshot(
    reuse: str, binding: str, positions: list[tuple[str | int, ...]], *, now: datetime
) -> Snapshot:
    if len(positions) > MAX_SNAPSHOT_ITEMS:
        raise SnapshotUnavailable("Snapshot result exceeds its item capacity.")
    snapshot_id = uuid4().hex
    body = {
        "v": 1,
        "id": snapshot_id,
        "binding": binding,
        "created": int(now.timestamp()),
        "expires": int(now.timestamp()) + 60,
        "positions": positions,
    }
    raw = json.dumps(body, separators=(",", ":"))
    if len(raw.encode()) > MAX_SNAPSHOT_BYTES:
        raise SnapshotUnavailable("Snapshot exceeds its byte capacity.")
    try:
        value = _call("put", reuse, snapshot_id, raw)
        return _parse(value, binding)
    except (RedisError, ValueError, TypeError, KeyError, OverflowError, RecursionError) as exc:
        raise SnapshotUnavailable("Snapshot admission unavailable; retry shortly.") from exc


def load_snapshot(snapshot_id: str, binding: str, *, now: datetime) -> Snapshot:
    try:
        snapshot = _parse(_call("get", snapshot_id), binding)
        if snapshot.id != snapshot_id or snapshot.expires_at <= now:
            raise ValueError("Snapshot expired")
        return snapshot
    except (RedisError, ValueError, TypeError, KeyError, OverflowError, RecursionError) as exc:
        raise InvalidCursor("Snapshot unavailable or expired; restart pagination.") from exc
