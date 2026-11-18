"""Bounded, atomic Redis state. No identity models, permissions or local fallback."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any

from redis.exceptions import RedisError

from app.errors import AdminRateLimited, AdminUnavailable
from app.extensions import redis_client

# A hash and expiry index per family: fixed key count and bounded encoded bytes.
# Cleanup work is bounded even after an extended idle period. Admission can fail
# closed until subsequent calls have reaped enough expired entries.
_COMMON = """
local stamp = tonumber(ARGV[1])
local dead = redis.call('ZRANGEBYSCORE', KEYS[2], '-inf', stamp, 'LIMIT', 0, 100)
for _, field in ipairs(dead) do
  redis.call('HDEL', KEYS[1], field)
  redis.call('ZREM', KEYS[2], field)
end
"""
_STATE = (
    _COMMON
    + """
local operation, field = ARGV[2], ARGV[3]
if operation == 'delete' then
  redis.call('HDEL', KEYS[1], field)
  redis.call('ZREM', KEYS[2], field)
  return false
end
if operation == 'put' then
  if redis.call('HEXISTS', KEYS[1], field) == 1 then return 'collision' end
  if redis.call('HLEN', KEYS[1]) >= 4096 then return 'capacity' end
  local encoded = ARGV[4]
  redis.call('HSET', KEYS[1], field, encoded)
  redis.call('ZADD', KEYS[2], tonumber(ARGV[5]), field)
  redis.call('PEXPIRE', KEYS[1], 28800000)
  redis.call('PEXPIRE', KEYS[2], 28800000)
  return encoded
end
local encoded = redis.call('HGET', KEYS[1], field)
if not encoded then return false end
local ok, value = pcall(cjson.decode, encoded)
if not ok or type(value) ~= 'table' or type(value.absolute) ~= 'number'
  or type(value.expires) ~= 'number' or type(value.seen) ~= 'number'
  or type(value.payload) ~= 'string' or value.expires > value.absolute
  or value.absolute > value.seen + 28800000 then return 'corrupt' end
if stamp >= value.expires or stamp >= value.absolute then
  redis.call('HDEL', KEYS[1], field)
  redis.call('ZREM', KEYS[2], field)
  return false
end
if operation == 'touch' then
  value.seen = math.max(stamp, value.seen)
  value.expires = math.min(value.absolute, value.seen + 1800000)
  encoded = cjson.encode(value)
  redis.call('HSET', KEYS[1], field, encoded)
  redis.call('ZADD', KEYS[2], value.expires, field)
end
return encoded
"""
)
_LIMITS = (
    _COMMON
    + """
local buckets = cjson.decode(ARGV[2])
local ending = (math.floor(stamp / 60000) + 1) * 60000
local missing = 0
for _, bucket in ipairs(buckets) do
  if redis.call('HEXISTS', KEYS[1], bucket[1]) == 0 then missing = missing + 1 end
end
if redis.call('HLEN', KEYS[1]) + missing > 8192 then return -1 end
local rejected = false
for _, bucket in ipairs(buckets) do
  local count = redis.call('HGET', KEYS[1], bucket[1])
  if count and (not tonumber(count) or tonumber(count) < 0) then return -1 end
  count = math.min(tonumber(count or '0') + 1, bucket[2] + 1)
  redis.call('HSET', KEYS[1], bucket[1], count)
  redis.call('ZADD', KEYS[2], ending, bucket[1])
  if count > bucket[2] then rejected = true end
end
redis.call('PEXPIRE', KEYS[1], 60000)
redis.call('PEXPIRE', KEYS[2], 60000)
if rejected then return ending - stamp end
return 0
"""
)
_FAILURE = (
    _COMMON
    + """
local field = ARGV[2]
local encoded = redis.call('HGET', KEYS[1], field)
local value = {failures=0, locked=0}
if encoded then
  local ok, decoded = pcall(cjson.decode, encoded)
  if not ok or type(decoded) ~= 'table' or type(decoded.failures) ~= 'number'
    or type(decoded.locked) ~= 'number' or decoded.failures < 0 or decoded.failures > 5
    or decoded.failures ~= math.floor(decoded.failures) or decoded.locked < 0
    then return 'corrupt' end
  value = decoded
end
if value.locked > 0 and stamp >= value.locked then value = {failures=0, locked=0} end
if ARGV[3] == 'fail' and value.locked <= stamp then
  if not encoded and redis.call('HLEN', KEYS[1]) >= 4096 then return 'capacity' end
  value.failures = math.min(5, value.failures + 1)
  if value.failures == 5 then value.locked = stamp + 900000 end
  redis.call('HSET', KEYS[1], field, cjson.encode(value))
  redis.call('ZADD', KEYS[2], math.max(value.locked, stamp + 900000), field)
  redis.call('PEXPIRE', KEYS[1], 900000)
  redis.call('PEXPIRE', KEYS[2], 900000)
end
if ARGV[3] == 'clear' then
  redis.call('HDEL', KEYS[1], field)
  redis.call('ZREM', KEYS[2], field)
end
return cjson.encode(value)
"""
)


def _eval(script: str, family: str, *args: object) -> Any:
    try:
        return redis_client.client.eval(
            script,
            2,
            f"admin:v1:{family}:data",
            f"admin:v1:{family}:expiry",
            *(str(arg) for arg in args),
        )
    except (RedisError, ValueError, TypeError):
        raise AdminUnavailable("Admin state is unavailable.") from None


@dataclass(frozen=True, repr=False)
class Entry:
    payload: dict[str, Any]
    seen: int
    expires: int
    absolute: int


def state(
    family: str,
    field: str,
    stamp: int,
    *,
    operation: str = "read",
    payload: dict[str, Any] | None = None,
    absolute: int = 0,
    idle: int = 0,
) -> Entry | None:
    if family not in {"sessions", "preauth"} or operation not in {"put", "read", "touch", "delete"}:
        raise ValueError("Unsupported admin state operation")
    if operation == "touch" and family != "sessions":
        raise ValueError("Preauth contexts cannot renew")
    ending = min(absolute, stamp + idle)
    encoded = json.dumps(
        {"payload": json.dumps(payload), "seen": stamp, "expires": ending, "absolute": absolute},
        separators=(",", ":"),
    )
    if operation == "put" and (
        len(encoded.encode()) > 2048 or not stamp < ending <= stamp + 28800000
    ):
        raise AdminUnavailable("Admin state bounds exceeded.")
    raw = _eval(_STATE, family, stamp, operation, field, encoded, ending)
    if raw is None:
        return None
    try:
        value = json.loads(raw)
        body = json.loads(value["payload"])
        if not isinstance(body, dict) or any(
            type(value[k]) is not int for k in ("seen", "expires", "absolute")
        ):
            raise ValueError("Invalid state")
        return Entry(body, value["seen"], value["expires"], value["absolute"])
    except (ValueError, TypeError, KeyError):
        raise AdminUnavailable("Admin state is unavailable.") from None


def take_limits(buckets: list[tuple[str, int]], stamp: int) -> None:
    if not 1 <= len(buckets) <= 4 or any(not 1 <= limit <= 60 for _, limit in buckets):
        raise ValueError("Unsupported admin quota")
    bound = [(f"{name}:{stamp // 60000}", limit) for name, limit in buckets]
    result = int(_eval(_LIMITS, "limits", stamp, json.dumps(bound)))
    if result < 0:
        raise AdminUnavailable("Admin limiting is unavailable.")
    if result:
        raise AdminRateLimited(math.ceil(result / 1000))


def failure(identity: str, stamp: int, *, operation: str = "read") -> tuple[int, int]:
    if operation not in {"read", "fail", "clear"}:
        raise ValueError("Unsupported failure operation")
    raw = _eval(_FAILURE, "failures", stamp, identity, operation)
    try:
        value = json.loads(raw)
        failures, locked = value["failures"], value["locked"]
        if type(failures) is not int or not 0 <= failures <= 5 or type(locked) is not int:
            raise ValueError("Invalid failure state")
        return failures, locked
    except (ValueError, TypeError, KeyError):
        raise AdminUnavailable("Admin limiting is unavailable.") from None
