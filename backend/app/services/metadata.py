"""Transactional publication of public metadata dependency versions."""

from threading import Lock

from flask import has_app_context
from sqlalchemy import event
from sqlalchemy.orm import ORMExecuteState, Session

from app.core.cache import invalidate_after_commit
from app.models.categories import Category
from app.models.publishers import Publisher
from app.models.tags import Tag

_LOCK = Lock()
_SCOPES = {Category: "categories", Tag: "tags", Publisher: "publishers"}


def _before_flush(session: Session, context: object, instances: object) -> None:
    if not has_app_context():
        return
    scopes = {
        _SCOPES[type(value)] for value in session.new | session.deleted if type(value) in _SCOPES
    }
    scopes.update(
        _SCOPES[type(value)]
        for value in session.dirty
        if type(value) in _SCOPES and session.is_modified(value, include_collections=False)
    )
    if scopes:
        invalidate_after_commit(scopes, session=session)


def _dml(state: ORMExecuteState) -> None:
    if (
        has_app_context()
        and (state.is_insert or state.is_update or state.is_delete)
        and state.bind_mapper is not None
        and state.bind_mapper.class_ in _SCOPES
    ):
        invalidate_after_commit([_SCOPES[state.bind_mapper.class_]], session=state.session)


def init_metadata_invalidation() -> None:
    with _LOCK:
        for name, callback in (("before_flush", _before_flush), ("do_orm_execute", _dml)):
            if not event.contains(Session, name, callback):
                event.listen(Session, name, callback)
