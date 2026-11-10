"""Scalar cache scopes and transaction-local post-commit invalidation.

Core never queries business models. Services capture all scopes before committing.
"""

import hashlib
import json
import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from threading import Lock
from typing import cast
from uuid import uuid4

from flask import Flask, current_app
from sqlalchemy import event
from sqlalchemy.orm import Session, SessionTransaction
from werkzeug.local import LocalProxy

from app.extensions import db, redis_client

logger = logging.getLogger(__name__)
DICTIONARY_SCOPE = "tag_dictionary"
GENERATION_KEY = "cache:generation"
_INFO_KEY = "naijanews_cache_intent"
_INSTALL_LOCK = Lock()
Dispatcher = Callable[[tuple[str, ...]], None]

# Generation protects Redis resets; per-scope epochs protect partial eviction
# without invalidating unrelated scopes. Counter keys remain integer-compatible.
_VERSIONS = """
local server = string.match(redis.call('INFO', 'server'), 'run_id:([%x]+)')
if not server then return redis.error_reply('Redis server identity unavailable') end
local generation = redis.call('GET', KEYS[1])
local invalid = {}
local epochs = {}
for i = 2, #KEYS, 2 do
  local v = redis.call('GET', KEYS[i])
  epochs[i] = redis.call('GET', KEYS[i+1])
  if not v or (v ~= '0' and not string.match(v, '^[1-9]%d*$'))
     or tonumber(v) >= 4503599627370496 then
    invalid[i] = true
  end
end
if not generation or #generation ~= 32 or not string.match(generation, '^%x+$') then
  generation = ARGV[1]
  redis.call('SET', KEYS[1], generation)
end
local result = {server .. ':' .. generation}
for i = 2, #KEYS, 2 do
  if invalid[i] then redis.call('SET', KEYS[i], '0') end
  local epoch = epochs[i]
  if invalid[i] or not epoch or #epoch ~= 32 or not string.match(epoch, '^%x+$') then
    epoch = ARGV[1]
    redis.call('SET', KEYS[i+1], epoch)
  end
  if ARGV[2] == '1' then redis.call('INCR', KEYS[i]) end
  table.insert(result, epoch)
  table.insert(result, redis.call('GET', KEYS[i]))
end
return result
"""


def normalise_scopes(scopes: Iterable[str]) -> tuple[str, ...]:
    result = set(scopes)
    for scope in result:
        if not isinstance(scope, str) or len(scope) > 200 or any(ord(c) < 32 for c in scope):
            raise ValueError("Invalid cache scope")
        if scope in {"global", DICTIONARY_SCOPE, "categories", "tags", "publishers"}:
            continue
        kind, sep, value = scope.partition(":")
        if not sep or not value or kind not in {"category", "tag", "publisher", "story"}:
            raise ValueError("Unknown cache scope")
        if kind == "story" and (not value.isascii() or not value.isdigit() or int(value) < 1):
            raise ValueError("Invalid story scope")
    return tuple(sorted(result))


def frontend_tags(scopes: Iterable[str]) -> tuple[str, ...]:
    return tuple(
        sorted(
            {
                "articles" if s == "global" else s
                for s in normalise_scopes(scopes)
                if s not in {DICTIONARY_SCOPE, "categories", "tags", "publishers"}
            }
        )
    )


@dataclass(frozen=True)
class ScopeVersions:
    generation: str
    versions: tuple[tuple[str, int], ...]
    epochs: tuple[tuple[str, str], ...]

    @property
    def identity(self) -> str:
        """Opaque key/ETag component including every reset/eviction safeguard."""
        payload = json.dumps((self.generation, self.epochs, self.versions), separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _versions(scopes: Iterable[str], *, increment: bool) -> ScopeVersions:
    selected = normalise_scopes(scopes)
    keys = [GENERATION_KEY, *(key for scope in selected for key in (f"v:{scope}", f"e:{scope}"))]
    # redis-py's shared sync/async annotations omit Lua's array response shape.
    values = cast(
        list[str | int],
        redis_client.client.eval(_VERSIONS, len(keys), *keys, uuid4().hex, str(int(increment))),
    )
    return ScopeVersions(
        str(values[0]),
        tuple((s, int(v)) for s, v in zip(selected, values[2::2], strict=True)),
        tuple((s, str(v)) for s, v in zip(selected, values[1::2], strict=True)),
    )


def read_versions(scopes: Iterable[str]) -> ScopeVersions:
    """Consumers use identity (generation, epochs, counters); errors mean bypass cache."""
    return _versions(scopes, increment=False)


def bump_versions(scopes: Iterable[str]) -> ScopeVersions:
    return _versions(scopes, increment=True)


@dataclass
class _Pending:
    app: Flask
    scopes: dict[SessionTransaction, set[str]] = field(default_factory=dict)


def invalidate_after_commit(scopes: Iterable[str], *, session: Session | None = None) -> None:
    selected = normalise_scopes(scopes)
    if not selected:
        return
    active = session if session is not None else db.session()
    transaction = active.get_nested_transaction() or active.get_transaction()
    if transaction is None:
        active.begin()
        transaction = active.get_transaction()
    if transaction is None:
        raise RuntimeError("Cache invalidation requires a transaction")
    app = cast(LocalProxy[Flask], current_app)._get_current_object()
    pending = cast(_Pending, active.info.setdefault(_INFO_KEY, _Pending(app)))
    if pending.app is not app:
        raise RuntimeError("A cache transaction cannot span Flask applications")
    pending.scopes.setdefault(transaction, set()).update(selected)


def _publish(app: Flask, scopes: set[str]) -> None:
    with app.app_context():
        try:
            bump_versions(scopes)
        except Exception as exc:
            logger.warning(
                "cache_version_publication_failed", extra={"error_type": type(exc).__name__}
            )
        tags = frontend_tags(scopes)
        if tags:
            try:
                dispatch = cast(Dispatcher, app.extensions["cache_dispatcher"])
                dispatch(tags)
            except Exception as exc:
                logger.warning("cache_dispatch_failed", extra={"error_type": type(exc).__name__})


def _after_commit(session: Session) -> None:
    pending = cast(_Pending | None, session.info.get(_INFO_KEY))
    if pending is None:
        return
    transaction = session.get_nested_transaction() or session.get_transaction()
    if transaction is None:
        return
    scopes = pending.scopes.pop(transaction, set())
    if transaction.parent is not None:
        pending.scopes.setdefault(transaction.parent, set()).update(scopes)
    else:
        session.info.pop(_INFO_KEY, None)
        if scopes:
            _publish(pending.app, scopes)


def _after_rollback(session: Session) -> None:
    pending = cast(_Pending | None, session.info.get(_INFO_KEY))
    transaction = session.get_nested_transaction() or session.get_transaction()
    if pending is not None and transaction is not None:
        pending.scopes.pop(transaction, None)


def _after_soft_rollback(session: Session, transaction: SessionTransaction) -> None:
    pending = cast(_Pending | None, session.info.get(_INFO_KEY))
    if pending is not None:
        pending.scopes.pop(transaction, None)


def _after_transaction_end(session: Session, transaction: SessionTransaction) -> None:
    pending = cast(_Pending | None, session.info.get(_INFO_KEY))
    if transaction.parent is None:
        session.info.pop(_INFO_KEY, None)
    elif pending is not None:
        pending.scopes.pop(transaction, None)


def init_cache(app: Flask, dispatcher: Dispatcher) -> None:
    app.extensions["cache_dispatcher"] = dispatcher
    with _INSTALL_LOCK:
        for name, callback in (
            ("after_commit", _after_commit),
            ("after_rollback", _after_rollback),
            ("after_soft_rollback", _after_soft_rollback),
            ("after_transaction_end", _after_transaction_end),
        ):
            if not event.contains(Session, name, callback):
                event.listen(Session, name, callback)
