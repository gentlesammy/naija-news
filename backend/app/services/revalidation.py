"""Distributed trailing delivery of fixed-window revalidation batches.

Redis stores pending revisions, deadlines and leased snapshots. A periodic sweep
recovers lost task publication and crashed consumers; Redis is not a DB outbox.
"""

import logging
from collections.abc import Callable, Iterable
from typing import cast
from uuid import uuid4

from flask import current_app

from app.core.revalidate import MAX_TAGS, normalise_tags, send_revalidation
from app.extensions import redis_client

logger = logging.getLogger(__name__)
WINDOW_MS = 10_000
LEASE_MS = 60_000
MIN_SEND_LEASE_MS = 30_000
STATE_TTL = 86_400
MAX_ATTEMPTS = 5
_KEYS = (
    "revalidate:pending",
    "revalidate:due",
    "revalidate:inflight",
    "revalidate:lease",
    "revalidate:cooldown",
    "revalidate:attempts",
)
_SCHEDULE_KEY = "revalidate:scheduled"
Scheduler = Callable[[float, str], None]

_CLOCK = """
local now = tonumber(ARGV[1])
if not now then
  local clock = redis.call('TIME')
  now = tonumber(clock[1]) * 1000 + math.floor(tonumber(clock[2]) / 1000)
end
"""
_EXPIRE = """
for _, i in ipairs({1,2,3,5,6}) do redis.call('EXPIRE', KEYS[i], 86400) end
"""
_QUEUE = (
    _CLOCK
    + """
local new = 0
for i = 3, #ARGV do
  if redis.call('HEXISTS', KEYS[1], ARGV[i]) == 0 then new = new + 1 end
end
if redis.call('HLEN', KEYS[1]) + new > 10000 then
  return redis.error_reply('revalidation pending limit exceeded')
end
redis.call('ZREMRANGEBYSCORE', KEYS[5], '-inf', now)
for i = 3, #ARGV do
  local tag = ARGV[i]
  redis.call('HSET', KEYS[1], tag, ARGV[2])
  redis.call('HSET', KEYS[6], tag, '0')
  if not redis.call('ZSCORE', KEYS[2], tag) then
    local allowed = tonumber(redis.call('ZSCORE', KEYS[5], tag)) or 0
    redis.call('ZADD', KEYS[2], math.max(now + 10000, allowed), tag)
  end
end
"""
    + _EXPIRE
    + """
local due = redis.call('ZRANGE', KEYS[2], 0, 0, 'WITHSCORES')
return {tostring(now), due[2] or '-1'}
"""
)

_CLAIM = (
    _CLOCK
    + """
if redis.call('EXISTS', KEYS[4]) == 1 then return {'busy', tostring(now), 0} end
-- A missing lease with an inflight snapshot means a consumer died. Recover only
-- its bounded snapshot, preserving pending revisions and later deadlines.
local abandoned = redis.call('HGETALL', KEYS[3])
for i = 1, #abandoned, 2 do
  local tag = abandoned[i]
  if redis.call('HEXISTS', KEYS[1], tag) == 0 then
    redis.call('HSET', KEYS[1], tag, abandoned[i+1])
  end
  local due = tonumber(redis.call('ZSCORE', KEYS[2], tag)) or now
  local allowed = tonumber(redis.call('ZSCORE', KEYS[5], tag)) or now
  redis.call('ZADD', KEYS[2], math.max(now, due, allowed), tag)
end
redis.call('DEL', KEYS[3])
local tags = redis.call('ZRANGEBYSCORE', KEYS[2], '-inf', now, 'LIMIT', 0, tonumber(ARGV[3]))
if #tags == 0 then return {'waiting', tostring(now), 0} end
redis.call('SET', KEYS[4], ARGV[2], 'PX', 60000)
local result = {'claimed', tostring(now), 0}
for _, tag in ipairs(tags) do
  local revision = redis.call('HGET', KEYS[1], tag)
  redis.call('ZREM', KEYS[2], tag)
  local attempts = tonumber(redis.call('HGET', KEYS[6], tag)) or 0
  if revision and attempts < 5 then
    redis.call('HSET', KEYS[6], tag, attempts + 1)
    redis.call('HSET', KEYS[3], tag, revision)
    table.insert(result, tag)
  elseif revision then
    redis.call('HDEL', KEYS[1], tag)
    redis.call('HDEL', KEYS[6], tag)
    result[3] = result[3] + 1
  end
end
if #result == 3 then redis.call('DEL', KEYS[4]); result[1] = 'waiting' end
"""
    + _EXPIRE
    + "return result"
)

_FINISH = (
    _CLOCK
    + """
if redis.call('GET', KEYS[4]) ~= ARGV[2] then return {-1, tostring(now), '-1'} end
local snapshot = redis.call('HGETALL', KEYS[3])
local dropped = 0
for i = 1, #snapshot, 2 do
  local tag, revision = snapshot[i], snapshot[i+1]
  local current = redis.call('HGET', KEYS[1], tag)
  if ARGV[3] == '1' then
    redis.call('ZADD', KEYS[5], now + 10000, tag)
    if current == revision then
      redis.call('HDEL', KEYS[1], tag)
      redis.call('ZREM', KEYS[2], tag)
      redis.call('HDEL', KEYS[6], tag)
    elseif current then
      local due = tonumber(redis.call('ZSCORE', KEYS[2], tag)) or now
      redis.call('ZADD', KEYS[2], math.max(due, now + 10000), tag)
    end
  elseif current then
    local attempts = tonumber(redis.call('HGET', KEYS[6], tag)) or 0
    if attempts >= 5 then
      redis.call('HDEL', KEYS[1], tag)
      redis.call('HDEL', KEYS[6], tag)
      redis.call('ZREM', KEYS[2], tag)
      dropped = dropped + 1
    else
      redis.call('HSET', KEYS[6], tag, attempts)
      local retry = math.min(60000, 10000 * math.pow(2, math.max(0, attempts-1)))
      local due = tonumber(redis.call('ZSCORE', KEYS[2], tag)) or now
      redis.call('ZADD', KEYS[2], math.max(due, now + retry), tag)
    end
  end
end
redis.call('DEL', KEYS[3], KEYS[4])
"""
    + _EXPIRE
    + """
local due = redis.call('ZRANGE', KEYS[2], 0, 0, 'WITHSCORES')
return {dropped, tostring(now), due[2] or '-1'}
"""
)

_RESERVE = """
local current = redis.call('GET', KEYS[1])
if current then
  local due = tonumber(string.match(current, ':(%d+)$'))
  if due and due <= tonumber(ARGV[1]) then return 0 end
end
local ttl = math.max(30000, tonumber(ARGV[1])-tonumber(ARGV[3])+30000)
redis.call('SET', KEYS[1], ARGV[2] .. ':' .. ARGV[1], 'PX', ttl)
return 1
"""
_CLEAR_TICKET = """
local current = redis.call('GET', KEYS[1])
if current and string.sub(current, 1, 32) == ARGV[1] then
  return redis.call('DEL', KEYS[1])
end
return 0
"""


def _clock_arg(now: float | None) -> str:
    return "" if now is None else str(round(now * 1000))


def _schedule_next(now_ms: int, due_ms: int) -> None:
    if due_ms < 0:
        return
    client = redis_client.client
    token = uuid4().hex
    if not cast(int, client.eval(_RESERVE, 1, _SCHEDULE_KEY, str(due_ms), token, str(now_ms))):
        return
    try:
        schedule = cast(Scheduler, current_app.extensions["revalidation_schedule"])
        schedule(max(0.0, (due_ms - now_ms) / 1000), token)
    except Exception as exc:
        client.eval(_CLEAR_TICKET, 1, _SCHEDULE_KEY, token)
        logger.warning("revalidation_enqueue_failed", extra={"error_type": type(exc).__name__})


def queue_revalidation(tags: Iterable[str], *, now: float | None = None) -> None:
    if not current_app.config["REVALIDATION_ENABLED"]:
        return
    selected = normalise_tags(tags)
    if not selected:
        return
    result = _run(_QUEUE, _clock_arg(now), uuid4().hex, *selected)
    _schedule_next(int(result[0]), int(float(result[1])))


def _claim_batch(token: str, *, now: float | None = None) -> tuple[str, int, tuple[str, ...]]:
    result = _run(_CLAIM, _clock_arg(now), token, str(MAX_TAGS))
    if int(result[2]):
        logger.warning("revalidation_retries_exhausted", extra={"tag_count": int(result[2])})
    return str(result[0]), int(result[1]), tuple(str(tag) for tag in result[3:])


def _finish_batch(token: str, success: bool, *, now: float | None = None) -> tuple[int, int, int]:
    result = _run(_FINISH, _clock_arg(now), token, str(int(success)))
    return int(result[0]), int(result[1]), int(float(result[2]))


def flush_revalidation(*, ticket: str | None = None, now: float | None = None) -> str:
    """One bounded batch; late arrivals survive acknowledgements and stale leases."""
    if not current_app.config["REVALIDATION_ENABLED"]:
        return "disabled"
    client = redis_client.client
    if ticket is not None:
        client.eval(_CLEAR_TICKET, 1, _SCHEDULE_KEY, ticket)
    token = uuid4().hex
    status, clock, tags = _claim_batch(token, now=now)
    if status == "busy":
        return "busy"  # owner schedules remaining work; beat recovers expired owners
    if status == "waiting":
        due = cast(list[tuple[str, float]], client.zrange("revalidate:due", 0, 0, withscores=True))
        if due:
            _schedule_next(clock, int(due[0][1]))
        return "waiting"
    if (
        client.get("revalidate:lease") != token
        or cast(int, client.pttl("revalidate:lease")) < MIN_SEND_LEASE_MS
    ):
        return "lost_lease"
    try:
        success = send_revalidation(tags)
    except Exception as exc:
        logger.warning("revalidation_send_failed", extra={"error_type": type(exc).__name__})
        success = False
    dropped, clock, due_ms = _finish_batch(token, success, now=now)
    if dropped < 0:
        return "lost_lease"
    if dropped:
        logger.warning("revalidation_retries_exhausted", extra={"tag_count": dropped})
    _schedule_next(clock, due_ms)
    return "sent" if success else "retry"


def _run(script: str, *args: str) -> list[str | int]:
    # Synchronous Redis Lua arrays are not described by redis-py's shared stubs.
    return cast(list[str | int], redis_client.client.eval(script, len(_KEYS), *_KEYS, *args))
