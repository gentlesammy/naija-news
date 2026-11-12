"""Literal alias matching and an app-owned, bounded-age dictionary cache."""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from threading import Lock
from time import monotonic
from typing import Any

from flask import current_app, has_app_context
from redis.exceptions import RedisError
from sqlalchemy import event
from sqlalchemy.orm import ORMExecuteState, Session

from app.core.cache import DICTIONARY_SCOPE, invalidate_after_commit
from app.core.entries import TagAssignment
from app.core.text import contains_phrase, normalise_text
from app.extensions import db, redis_client
from app.models.tags import Tag, TagAlias

logger = logging.getLogger(__name__)

# Stage 3.6's committed dictionary mutations must bump this protocol key.
DICTIONARY_VERSION_KEY = "v:tag_dictionary"
DICTIONARY_MAX_AGE_SECONDS = 60.0
VERSION_RETRY_SECONDS = 5.0
_LISTENER_LOCK = Lock()


def _dictionary_flush(session: Session, flush_context: object, instances: object) -> None:
    if not has_app_context():
        return
    if any(isinstance(value, (Tag, TagAlias)) for value in session.new | session.deleted) or any(
        isinstance(value, (Tag, TagAlias)) and session.is_modified(value, include_collections=False)
        for value in session.dirty
    ):
        invalidate_after_commit([DICTIONARY_SCOPE], session=session)


def _dictionary_dml(state: ORMExecuteState) -> None:
    if (
        has_app_context()
        and (state.is_update or state.is_delete or state.is_insert)
        and state.bind_mapper is not None
        and state.bind_mapper.class_ in (Tag, TagAlias)
    ):
        invalidate_after_commit([DICTIONARY_SCOPE], session=state.session)


def init_dictionary_invalidation() -> None:
    """Track ORM writes and ORM DML, including seed flushes, once per process."""
    with _LISTENER_LOCK:
        for name, callback in (
            ("before_flush", _dictionary_flush),
            ("do_orm_execute", _dictionary_dml),
        ):
            if not event.contains(Session, name, callback):
                event.listen(Session, name, callback)


@dataclass(frozen=True)
class AliasRule:
    tag_id: int
    alias: str
    is_acronym: bool = False
    is_ambiguous: bool = False


def match_aliases(
    title: str,
    summary: str | None,
    aliases: Sequence[AliasRule],
    *,
    existing_tags: Sequence[TagAssignment] = (),
) -> tuple[TagAssignment, ...]:
    """Match each field independently; ambiguous aliases need independent evidence.

    Rules represent active tags only. No two ambiguous matches can validate each
    other, and extra aliases of the same tag are not independent corroboration.
    Manual links retain their provenance; negative overrides need future storage.
    """
    texts = (normalise_text(title), normalise_text(summary or ""))
    certain: set[int] = set()
    ambiguous: set[int] = set()
    for rule in aliases:
        alias = normalise_text(rule.alias)
        if not alias or (len(alias.replace(" ", "")) < 4 and not rule.is_acronym):
            continue
        if any(contains_phrase(text, alias) for text in texts):
            (ambiguous if rule.is_ambiguous else certain).add(rule.tag_id)
    matched = certain | {tag_id for tag_id in ambiguous if certain - {tag_id}}
    selected = {tag_id: TagAssignment(tag_id, "alias_match") for tag_id in matched}
    for assignment in existing_tags:
        if assignment.source == "manual":
            selected[assignment.tag_id] = assignment
    return tuple(selected[tag_id] for tag_id in sorted(selected))


def _load_aliases() -> tuple[AliasRule, ...]:
    # Use a separate read-only connection so a long-lived app cache cannot retain
    # uncommitted edits from the caller's scoped session after a later rollback.
    with db.engine.connect() as connection:
        rows = connection.execute(
            db.select(TagAlias.tag_id, TagAlias.alias, TagAlias.is_acronym, TagAlias.is_ambiguous)
            .join(Tag, Tag.id == TagAlias.tag_id)
            .where(Tag.is_active.is_(True))
            .order_by(TagAlias.id)
        ).all()
    return tuple(
        AliasRule(row.tag_id, normalise_text(row.alias), row.is_acronym, row.is_ambiguous)
        for row in rows
    )


def _read_dictionary_version() -> str | None:
    value = redis_client.client.get(DICTIONARY_VERSION_KEY)
    if value is None:
        return None
    version = str(value)
    if not version.isascii() or not version.isdigit():
        raise ValueError("Dictionary version must be a nonnegative integer")
    return version


class _DictionaryCache:
    def __init__(self) -> None:
        self.aliases: tuple[AliasRule, ...] | None = None
        self.version: str | None = None
        self.loaded_at = 0.0
        self.retry_at = 0.0
        self.lock = Lock()

    def get(self) -> tuple[AliasRule, ...]:
        with self.lock:
            now = monotonic()
            version: str | None = None
            version_known = False
            if now >= self.retry_at:
                try:
                    version = _read_dictionary_version()
                    version_known = True
                    self.retry_at = 0.0
                except (RedisError, ValueError) as exc:
                    self.retry_at = now + VERSION_RETRY_SECONDS
                    logger.warning(
                        "tag_dictionary_version_unavailable", extra={"error": type(exc).__name__}
                    )
            if (
                self.aliases is None
                or now - self.loaded_at >= DICTIONARY_MAX_AGE_SECONDS
                or (version_known and version != self.version)
            ):
                # A failed DB reload propagates; never keep returning an expired
                # snapshot indefinitely by advancing its freshness timestamp.
                aliases = _load_aliases()
                self.aliases = aliases
                self.loaded_at = monotonic()
                self.version = version if version_known else None
            return self.aliases


def get_dictionary() -> tuple[AliasRule, ...]:
    """Resolve the cache through the current app; no process-global ORM state."""
    cache = current_app.extensions.setdefault("tag_dictionary", _DictionaryCache())
    if not isinstance(cache, _DictionaryCache):
        raise RuntimeError("Unexpected tag dictionary extension state")
    return cache.get()


def match_tags(
    title: str, summary: str | None = None, *, existing_tags: Sequence[TagAssignment] = ()
) -> tuple[TagAssignment, ...]:
    return match_aliases(title, summary, get_dictionary(), existing_tags=existing_tags)


def list_public_tags(**query: Any) -> dict[str, Any]:
    from app.services.public_cache import read_public
    from app.services.public_reference import list_reference

    return read_public("v1.tags.list", lambda: list_reference("tags", **query), **query)


def get_public_tag_detail(slug: str) -> dict[str, Any]:
    from app.services.public_cache import read_public
    from app.services.public_queries import get_public_tag

    return read_public(
        "v1.tags.detail", lambda: {"data": get_public_tag(slug), "meta": {}}, slug=slug
    )
