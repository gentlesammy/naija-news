"""Public metadata versions share the commit/savepoint lifecycle, including seeds."""

import pytest
from flask import Flask

from app.core.cache import read_versions
from app.extensions import db, redis_client
from app.services.seed import seed_all
from tests.factories import create_category, create_publisher, create_tag

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "scope,factory",
    [
        ("categories", create_category),
        ("tags", create_tag),
        ("publishers", create_publisher),
    ],
)
def test_metadata_commit_rollback_noop_and_delete(
    integration_app: Flask, clean_database: None, scope: str, factory
) -> None:
    redis_client.client.flushdb()
    before = read_versions([scope]).identity
    row = factory()
    db.session.flush()
    assert read_versions([scope]).identity == before
    db.session.commit()
    committed = read_versions([scope]).identity
    assert committed != before
    row.name = "Rolled back metadata"
    db.session.flush()
    db.session.rollback()
    assert read_versions([scope]).identity == committed
    row.name = row.name
    db.session.commit()
    assert read_versions([scope]).identity == committed
    row.name = "Committed new name"
    db.session.commit()
    updated = read_versions([scope]).identity
    assert updated != committed
    db.session.delete(row)
    db.session.commit()
    assert read_versions([scope]).identity != updated
    redis_client.client.flushdb()


def test_idempotent_seed_does_not_republish_metadata(
    integration_app: Flask, clean_database: None
) -> None:
    redis_client.client.flushdb()
    scopes = ["categories", "tags", "publishers"]
    empty = read_versions(scopes).identity
    seed_all(dry_run=True)
    assert read_versions(scopes).identity == empty
    seed_all()
    before = read_versions(scopes).identity
    counts = seed_all()
    assert all(count == 0 for count in counts.values())
    assert read_versions(scopes).identity == before
    redis_client.client.flushdb()


def test_metadata_savepoints_and_orm_dml(integration_app: Flask, clean_database: None) -> None:
    from sqlalchemy import update

    from app.models.tags import Tag

    redis_client.client.flushdb()
    tag = create_tag()
    db.session.commit()
    before = read_versions(["tags"]).identity
    with pytest.raises(RuntimeError), db.session.begin_nested():
        tag.name = "Rolled back nested name"
        db.session.flush()
        raise RuntimeError("rollback savepoint")
    db.session.commit()
    assert read_versions(["tags"]).identity == before
    with db.session.begin_nested():
        db.session.execute(
            update(Tag).where(Tag.id == tag.id).values(name="New name through ORM DML")
        )
    assert read_versions(["tags"]).identity == before
    db.session.commit()
    assert read_versions(["tags"]).identity != before
    redis_client.client.flushdb()
