"""Publication is commit ordered, rollback safe, and migration compatible."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Event

import pytest
from flask import Flask
from flask_migrate import downgrade, upgrade
from sqlalchemy import func, inspect, select

from app.extensions import db
from app.models.articles import Article
from app.models.publishers import Feed
from app.services.arrivals import read_state, register_public_arrivals
from app.services.stories import acquire_assignment_lock
from tests.factories import create_article, create_feed, create_publisher

pytestmark = pytest.mark.integration


def test_first_publication_rollback_and_reenable(
    integration_app: Flask, clean_database: None
) -> None:
    held = create_article(visibility="held")
    db.session.commit()
    register_public_arrivals([held.id])
    assert read_state().watermark == 0
    held.visibility = "visible"
    db.session.flush()
    register_public_arrivals([held.id])
    assert read_state().watermark == 1
    db.session.rollback()
    assert read_state().watermark == 0 and held.visibility == "held"
    held.visibility = "visible"
    db.session.flush()
    register_public_arrivals([held.id])
    db.session.commit()
    assert held.public_arrival_seq == 1
    held.visibility = "hidden"
    db.session.commit()
    register_public_arrivals([held.id])
    held.visibility = "visible"
    db.session.flush()
    register_public_arrivals([held.id])
    db.session.commit()
    assert read_state().watermark == held.public_arrival_seq == 1


def test_source_activation_allocates_first_arrival_only(
    integration_app: Flask, clean_database: None
) -> None:
    publisher = create_publisher(is_active=False)
    feed = create_feed(publisher=publisher)
    article = create_article(publisher=publisher, feed=feed)
    db.session.commit()
    register_public_arrivals([article.id])
    assert read_state().watermark == 0
    acquire_assignment_lock()
    publisher.is_active = True
    db.session.flush()
    register_public_arrivals([article.id])
    db.session.commit()
    assert article.public_arrival_seq == read_state().watermark == 1


def test_independent_writers_cannot_publish_out_of_commit_order(
    integration_app: Flask, clean_database: None
) -> None:
    publisher = create_publisher()
    feed = create_feed(publisher=publisher)
    feed_id, publisher_id = feed.id, publisher.id
    db.session.commit()
    db.session.remove()
    reserved, first_allocated, second_locked, release = (Event() for _ in range(4))
    client = integration_app.test_client()
    baseline = client.get("/api/v1/updates?since=initial").json["data"]["version"]

    def second_writer():
        with integration_app.app_context():
            # Reserving an article ID early must not give it an earlier arrival.
            article_id = db.session.scalar(
                select(func.nextval(func.pg_get_serial_sequence("articles", "id")))
            )
            db.session.commit()
            reserved.set()
            assert first_allocated.wait(30)
            acquire_assignment_lock()
            second_locked.set()
            feed = db.session.get(Feed, feed_id)
            article = create_article(publisher=feed.publisher, feed=feed, id=article_id)
            register_public_arrivals([article.id])
            pid = db.session.scalar(select(func.pg_backend_pid()))
            db.session.commit()
            return article.id, article.public_arrival_seq, pid

    def first_writer():
        with integration_app.app_context():
            assert reserved.wait(30)
            acquire_assignment_lock()
            feed = db.session.get(Feed, feed_id)
            assert feed.publisher_id == publisher_id
            article = create_article(publisher=feed.publisher, feed=feed)
            register_public_arrivals([article.id])
            pid = db.session.scalar(select(func.pg_backend_pid()))
            first_allocated.set()
            assert release.wait(30)
            db.session.commit()
            return article.id, article.public_arrival_seq, pid

    with ThreadPoolExecutor(max_workers=2) as pool:
        later = pool.submit(second_writer)
        earlier = pool.submit(first_writer)
        try:
            assert first_allocated.wait(30)
            assert not second_locked.wait(0.2)
            assert read_state().watermark == 0
            response = integration_app.test_client().get("/api/v1/articles")
            assert response.status_code == 200 and response.json["data"] == []
            poll = client.get("/api/v1/updates", query_string={"since": baseline})
            assert poll.status_code == 200 and poll.json["data"]["new_count"] == 0
        finally:
            release.set()
        first, second = earlier.result(timeout=120), later.result(timeout=120)
    assert first[0] > second[0]  # ID order is deliberately reversed.
    assert (first[1], second[1]) == (1, 2) and first[2] != second[2]
    assert read_state().watermark == 2
    poll = client.get("/api/v1/updates", query_string={"since": baseline})
    assert poll.status_code == 200 and poll.json["data"]["new_count"] == 2


def test_arrival_migration_backfills_only_eligible_rows_and_round_trips(
    integration_app: Flask, clean_database: None
) -> None:
    now = datetime.now(UTC)
    oldest = create_article(published_at=now - timedelta(days=2))
    newer = create_article(published_at=now)
    held = create_article(visibility="held")
    hidden = create_article(visibility="hidden")
    duplicate = create_article(duplicate_of_id=oldest.id)
    inactive = create_article()
    inactive.feed.is_active = False
    ids = [a.id for a in (oldest, newer, held, hidden, duplicate, inactive)]
    db.session.commit()
    directory = str(integration_app.config["MIGRATIONS_DIR"])
    db.session.remove()
    try:
        downgrade(directory=directory, revision="c31a001")
        assert "public_read_state" not in inspect(db.engine).get_table_names()
        assert "public_arrival_seq" not in {
            c["name"] for c in inspect(db.engine).get_columns("articles")
        }
        upgrade(directory=directory)
        values = dict(db.session.execute(select(Article.id, Article.public_arrival_seq)).all())
        assert [values[i] for i in ids] == [1, 2, None, None, None, None]
        assert read_state().watermark == 2
        db.session.remove()
        downgrade(directory=directory, revision="c31a001")
        upgrade(directory=directory)
        assert read_state().watermark == 2
    finally:
        db.session.remove()
        upgrade(directory=directory)
