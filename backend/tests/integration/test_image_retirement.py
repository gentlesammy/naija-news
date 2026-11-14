"""Real PostgreSQL compatibility and populated image retirement round trip."""

import re
from datetime import UTC, datetime
from email.utils import format_datetime
from pathlib import Path

import pytest
import respx
from flask_migrate import downgrade, upgrade
from sqlalchemy import inspect, text

from app.extensions import db
from app.models.articles import ArticleCategory
from tests.factories import create_article, create_category


@respx.mock
def test_fixture_ingestion_to_http_uses_categories_without_images(
    integration_app, clean_database, monkeypatch
):
    from app.core import security
    from app.extensions import redis_client
    from app.ingestion.pipeline import run_pipeline
    from tests.contracts import validate_response
    from tests.factories import create_feed, create_publisher

    redis_client.client.flushdb()
    monkeypatch.setattr(security, "resolve_host", lambda host, port: ["93.184.216.34"])
    category = create_category(slug="politics", sort_order=0)
    category_id = category.id
    feed = create_feed(
        publisher=create_publisher(allowed_domains=["punchng.com"]),
        default_category=category,
        approval_status="approved",
    )
    db.session.commit()
    fixture = Path(__file__).resolve().parents[1] / "fixtures/feeds/rss_sample.xml"
    # Keep the historical feed's image markup but use a current publication date.
    content = re.sub(
        r"<pubDate>[^<]*</pubDate>",
        f"<pubDate>{format_datetime(datetime.now(UTC))}</pubDate>",
        fixture.read_text(encoding="utf-8"),
    ).encode()
    respx.get(feed.url).respond(200, content=content)
    assert run_pipeline(feed.id).items_new == 3
    assert len(respx.calls) == 1  # No image or article-body downloads.
    assert "images" not in inspect(db.engine).get_table_names()
    db.session.remove()
    client = integration_app.test_client()
    response = client.get("/api/v1/articles")
    validate_response(response, "/api/v1/articles")
    assert response.status_code == 200
    article = response.json["data"][0]
    assert article["image"] is None and article["categories"][0]["id"] == category_id
    for path, contract in [
        (f"/api/v1/articles/{article['id']}", "/api/v1/articles/{id}"),
        ("/api/v1/search?q=Tinubu", "/api/v1/search"),
        ("/api/v1/stories", "/api/v1/stories"),
        (f"/api/v1/stories/{article['story_id']}", "/api/v1/stories/{id}"),
    ]:
        response = client.get(path)
        assert response.status_code == 200, response.json
        validate_response(response, contract)
        assert "punchng.com/images" not in response.get_data(as_text=True)
        data = response.json["data"]
        rows = data if isinstance(data, list) else [data]
        for row in rows:
            projection = row.get("lead_article", row)
            assert projection["image"] is None
            assert all(member["image"] is None for member in row.get("articles", []))
    assert not client.head("/api/v1/articles").data
    redis_client.client.flushdb()


@pytest.mark.parametrize("locked", [False, True])
def test_bounded_lead_reconciliation_preserves_manual_choices(
    integration_app, clean_database, locked
):
    from app.core import cache
    from app.extensions import redis_client
    from app.models.stories import StoryCluster
    from app.services.stories import acquire_assignment_lock, recompute_cluster
    from app.services.story_maintenance import reconcile_leads

    redis_client.client.flushdb()
    calls = []
    integration_app.extensions["cache_dispatcher"] = calls.append
    first = create_article(summary=None, published_at=datetime.now(UTC))
    second = create_article(
        summary="Useful summary",
        publisher=first.publisher,
        feed=first.feed,
        story_cluster=first.story_cluster,
        published_at=first.published_at,
    )
    cluster = first.story_cluster
    acquire_assignment_lock()
    recompute_cluster(cluster.id, reference_time=datetime.now(UTC))
    cluster.is_locked, cluster.lead_article_id = locked, first.id
    cluster_id, first_id, second_id = cluster.id, first.id, second.id
    db.session.commit()
    calls.clear()
    with db.engine.connect() as connection:
        arrival = connection.execute(
            text("SELECT last_arrival_seq FROM public_read_state")
        ).scalar_one()
    version = cache.read_versions(["global"]).identity
    db.session.remove()
    result = reconcile_leads(limit=1)
    assert result.examined == 1 and result.changed == (0 if locked else 1)
    assert db.session.get(StoryCluster, cluster_id).lead_article_id == (
        first_id if locked else second_id
    )
    assert bool(calls) is not locked
    assert (cache.read_versions(["global"]).identity == version) is locked
    assert (
        db.session.execute(text("SELECT last_arrival_seq FROM public_read_state")).scalar_one()
        == arrival
    )
    db.session.remove()
    assert reconcile_leads(limit=1).changed == 0


def test_reconciliation_is_bounded_and_rollback_discards_invalidation(
    integration_app, clean_database, monkeypatch
):
    from app.core import cache
    from app.errors import Conflict
    from app.extensions import redis_client
    from app.models.stories import StoryCluster
    from app.services.story_maintenance import reconcile_leads

    redis_client.client.flushdb()
    calls = []
    integration_app.extensions["cache_dispatcher"] = calls.append
    first, second = create_article(summary="First"), create_article(summary="Second")
    first_cluster, second_cluster = first.story_cluster_id, second.story_cluster_id
    db.session.commit()
    calls.clear()
    db.session.remove()
    version = cache.read_versions(["global"]).identity
    with monkeypatch.context() as patch:

        def fail_commit():
            raise RuntimeError("injected commit failure")

        patch.setattr(db.session, "commit", fail_commit)
        with pytest.raises(RuntimeError, match="injected"):
            reconcile_leads(limit=1)
    assert calls == [] and cache.read_versions(["global"]).identity == version
    assert db.session.get(StoryCluster, first_cluster).lead_article_id is None
    with pytest.raises(Conflict):
        reconcile_leads(limit=1)  # Caller-owned reads are not rolled back.
    assert db.session().in_transaction()
    db.session.remove()
    result = reconcile_leads(limit=1)
    assert result.examined == 1 and result.next_after_id == first_cluster
    assert db.session.get(StoryCluster, second_cluster).lead_article_id is None
    db.session.remove()
    following = reconcile_leads(after_id=result.next_after_id, limit=1)
    assert following.examined == 1 and following.next_after_id is None


pytestmark = pytest.mark.integration


def test_image_retirement_populated_round_trip(integration_app, clean_database):
    article = create_article(title="Category icon headline")
    expected_title = article.title
    category = create_category(slug="politics")
    db.session.add(ArticleCategory(article_id=article.id, category_id=category.id, source="manual"))
    article_id, category_id = article.id, category.id
    db.session.commit()
    db.session.remove()
    directory = str(integration_app.config["MIGRATIONS_DIR"])
    try:
        downgrade(directory=directory, revision="c510001")
        with db.engine.begin() as connection:
            connection.execute(
                text("INSERT INTO images (source_url_hash, source_url) VALUES (:hash, :url)"),
                {"hash": "a" * 64, "url": "https://example.com/photo.jpg"},
            )
            connection.execute(
                text(
                    "UPDATE articles SET image_id = (SELECT id FROM images LIMIT 1) WHERE id = :id"
                ),
                {"id": article_id},
            )
        upgrade(directory=directory)
        assert "images" not in inspect(db.engine).get_table_names()
        assert "image_id" not in {c["name"] for c in inspect(db.engine).get_columns("articles")}
        with db.engine.connect() as connection:
            assert (
                connection.execute(
                    text("SELECT title FROM articles WHERE id=:id"), {"id": article_id}
                ).scalar_one()
                == expected_title
            )
            assert (
                connection.execute(
                    text(
                        "SELECT category_id FROM article_categories "
                        "WHERE article_id=:id AND source='manual'"
                    ),
                    {"id": article_id},
                ).scalar_one()
                == category_id
            )
            assert connection.execute(
                text("SELECT search_vector IS NOT NULL FROM articles WHERE id=:id"),
                {"id": article_id},
            ).scalar_one()
        downgrade(directory=directory, revision="c510001")
        with db.engine.connect() as connection:
            assert connection.execute(text("SELECT count(*) FROM images")).scalar_one() == 0
            assert (
                connection.execute(
                    text("SELECT image_id FROM articles WHERE id=:id"), {"id": article_id}
                ).scalar_one()
                is None
            )
    finally:
        db.session.remove()
        upgrade(directory=directory)
