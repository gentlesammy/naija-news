"""Atomic, bounded admission for search representations; no domain or SQL imports."""

import hashlib
import math
from collections.abc import Callable, Mapping
from typing import Any

from redis.exceptions import RedisError

from app.core import response_cache
from app.core.response_cache import Representation, canonical
from app.errors import InvalidCursor

KEY = "public:query_responses:v1"
MAX_ENTRIES = 128
MAX_ENTRY_BYTES = 1024 * 1024
MAX_TOTAL_BYTES = 16 * 1024 * 1024

# Payloads and accounting share one Redis eviction unit. HKEYS is bounded by
# 256 fields, never a keyspace scan. Existing fills win without renewed expiry.
_STORE = """
local count=0
local bytes=0
local now=tonumber(ARGV[3])
for _,field in ipairs(redis.call('HKEYS',KEYS[1])) do
  if string.sub(field,1,2)=='m:' then
    local id=string.sub(field,3)
    local expires=tonumber(redis.call('HGET',KEYS[1],field))
    local size=redis.call('HSTRLEN',KEYS[1],'d:'..id)
    if not expires or expires<=now or size==0 then
      redis.call('HDEL',KEYS[1],field,'d:'..id)
    else count=count+1; bytes=bytes+size end
  end
end
local existing=redis.call('HGET',KEYS[1],'d:'..ARGV[2])
local expiry=tonumber(redis.call('HGET',KEYS[1],'m:'..ARGV[2]))
if not expiry or expiry<=now then
  redis.call('HDEL',KEYS[1],'d:'..ARGV[2],'m:'..ARGV[2])
  existing=false
end
if ARGV[1]=='get' then return existing or false end
if ARGV[1]=='delete' then
  if existing==ARGV[4] then redis.call('HDEL',KEYS[1],'d:'..ARGV[2],'m:'..ARGV[2]) end
  return false
end
if existing then return existing end
local size=string.len(ARGV[4])
if count>=tonumber(ARGV[6]) or size>tonumber(ARGV[7]) or bytes+size>tonumber(ARGV[8]) then
  return false
end
if tonumber(ARGV[5])<=now then return false end
redis.call('HSET',KEYS[1],'d:'..ARGV[2],ARGV[4],'m:'..ARGV[2],ARGV[5])
redis.call('PEXPIRE',KEYS[1],120000)
return ARGV[4]
"""


def _call(operation: str, key: str, body: str = "", expires: float = 0) -> Any:
    from app.extensions import redis_client

    return redis_client.client.eval(
        _STORE,
        1,
        KEY,
        operation,
        key,
        str(response_cache.now()),
        body,
        str(expires),
        str(MAX_ENTRIES),
        str(MAX_ENTRY_BYTES),
        str(MAX_TOTAL_BYTES),
    )


def read_representation(
    *,
    variant: Mapping[str, Any],
    identity: str,
    check: Callable[[], None],
    load: Callable[[], dict[str, Any]],
    validate: Callable[[Representation], None],
    time_varying: bool,
    deadline: float | None = None,
) -> Representation:
    """Caller owns SQL retries and identity; never relabel an old database read."""
    variant_id = hashlib.sha256(canonical(variant).encode()).hexdigest()
    key = hashlib.sha256((variant_id + ":" + identity).encode()).hexdigest()
    check()
    available = True
    try:
        raw = _call("get", key)
    except RedisError:
        raw, available = None, False
    cached = (
        response_cache._parse(raw, variant_id, identity)
        if isinstance(raw, str) and len(raw.encode()) <= MAX_ENTRY_BYTES
        else None
    )
    if cached is not None:
        try:
            validate(cached)
        except (ValueError, TypeError, KeyError, InvalidCursor):
            cached = None
    if cached is not None:
        check()
        return cached
    if raw and available:
        try:
            _call("delete", key, str(raw))
        except RedisError:
            available = False
    born = response_cache.now()
    with response_cache._snapshots() as references:
        payload = load()
    check()
    fallback = Representation(payload, snapshots=tuple(references))
    if not references or not available:
        return fallback
    expires = min(born + 60, *(s.expires_at.timestamp() for s in references))
    if deadline is not None:
        expires = min(expires, deadline)
    if time_varying:
        expires = min(expires, (math.floor(born / 5) + 1) * 5)
    candidate = Representation(payload, identity, variant_id, born, expires, tuple(references))
    validate(candidate)
    if not candidate.reusable:
        return fallback
    body = {
        "v": 1,
        "variant": variant_id,
        "identity": identity,
        "generated": born,
        "expires": expires,
        "payload": payload,
        "snapshots": [[s.id, s.binding] for s in references],
    }
    body["checksum"] = hashlib.sha256(canonical(body).encode()).hexdigest()
    encoded = canonical(body)
    if len(encoded.encode()) > MAX_ENTRY_BYTES:
        return fallback
    try:
        winner_raw = _call("put", key, encoded, expires)
    except RedisError:
        winner_raw = None
    check()
    if not winner_raw:
        return fallback
    winner = (
        response_cache._parse(winner_raw, variant_id, identity)
        if isinstance(winner_raw, str) and len(winner_raw.encode()) <= MAX_ENTRY_BYTES
        else None
    )
    if winner is not None:
        try:
            validate(winner)
        except (ValueError, TypeError, KeyError, InvalidCursor):
            winner = None
    check()
    return winner or fallback
