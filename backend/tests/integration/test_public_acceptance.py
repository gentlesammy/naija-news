"""Phase 4 acceptance: actual public responses and independent snapshot writers."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest
from flask_migrate import downgrade, upgrade
from sqlalchemy import inspect, select, update

from app.core import response_cache
from app.extensions import db, redis_client
from app.models.articles import ArticleCategory, ArticleTag
from app.models.tags import Tag
from tests.factories import create_article, create_category, create_tag

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def isolated(integration_app, clean_database):
    redis_client.client.flushdb()
    yield
    db.session.remove()
    redis_client.client.flushdb()


def test_filter_index_migration_round_trip_preserves_assignments(integration_app):
    article, category, tag = create_article(), create_category(), create_tag()
    db.session.add_all(
        [
            ArticleCategory(article_id=article.id, category_id=category.id, source="manual"),
            ArticleTag(article_id=article.id, tag_id=tag.id, source="manual"),
        ]
    )
    expected = (article.id, category.id, tag.id)
    db.session.commit()
    db.session.remove()
    directory = str(integration_app.config["MIGRATIONS_DIR"])
    indexes = {
        "article_categories": (
            "ix_article_categories_category_article",
            ["category_id", "article_id"],
        ),
        "article_tags": ("ix_article_tags_tag_article", ["tag_id", "article_id"]),
    }
    try:
        downgrade(directory=directory, revision="c430001")
        for table, (name, _) in indexes.items():
            assert name not in {index["name"] for index in inspect(db.engine).get_indexes(table)}
        upgrade(directory=directory)
        for table, (name, columns) in indexes.items():
            assert (
                next(
                    index
                    for index in inspect(db.engine).get_indexes(table)
                    if index["name"] == name
                )["column_names"]
                == columns
            )
        row = db.session.execute(
            select(ArticleCategory.article_id, ArticleCategory.category_id, ArticleTag.tag_id)
            .join(ArticleTag, ArticleTag.article_id == ArticleCategory.article_id)
            .where(ArticleCategory.source == "manual", ArticleTag.source == "manual")
        ).one()
        assert tuple(row) == expected
    finally:
        db.session.remove()
        upgrade(directory=directory)


@pytest.mark.parametrize("isolation", ["READ COMMITTED", "REPEATABLE READ"])
@pytest.mark.parametrize("change", ["rename", "insert"])
def test_snapshot_retry_restarts_the_owning_transaction(
    integration_app, monkeypatch, isolation, change
):
    from app.services import public_reference, public_snapshots

    frozen = datetime.now(UTC)

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return frozen

    monkeypatch.setattr(public_reference, "datetime", FrozenDateTime)
    monkeypatch.setattr(response_cache, "now", lambda: frozen.timestamp())
    db.session.remove()
    db.engine.update_execution_options(isolation_level=isolation)
    create_tag(slug="alpha", name="Alpha")
    tag = create_tag(slug="zulu", name="Zulu")
    tag_id = tag.id
    db.session.commit()
    db.session.remove()
    real_versions = public_snapshots.read_versions
    observations = []

    def writer():
        with integration_app.app_context():
            if change == "rename":
                db.session.execute(update(Tag).where(Tag.id == tag_id).values(name="Aardvark"))
            else:
                create_tag(slug="aardvark", name="Aardvark")
            db.session.commit()

    def versions(scopes):
        observations.append(1)
        # First capture has consumed its SQL cursor before its second version read.
        if len(observations) == 2:
            with ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(writer).result(timeout=30)
        return real_versions(scopes)

    monkeypatch.setattr(public_snapshots, "read_versions", versions)
    client = integration_app.test_client()
    first = client.get("/api/v1/tags?limit=1")
    assert first.status_code == 200, first.json
    expected = "zulu" if change == "rename" else "aardvark"
    assert first.json["data"][0]["slug"] == expected
    db.session.remove()
    assert client.get("/api/v1/tags?limit=1").json == first.json


def test_active_writer_cannot_publish_a_navigation_snapshot(integration_app):
    from app.core.snapshots import SNAPSHOT_KEY

    create_tag(slug="committed")
    db.session.commit()
    tag = create_tag(slug="uncommitted")
    tag_id = tag.id
    response = integration_app.test_client(isolate_app_context=False).get("/api/v1/tags")
    assert response.status_code == 503
    assert response.headers["Cache-Control"] == "no-store"
    assert redis_client.client.exists(SNAPSHOT_KEY) == 0
    assert db.session().in_transaction()
    assert db.session.get(Tag, tag_id) is tag
    db.session.rollback()
