"""Deterministic synthetic news; refuses every database except the disposable lab."""

import hashlib
import logging
import math
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any

from flask import Flask
from psycopg import sql
from sqlalchemy import (
    BigInteger,
    DateTime,
    Float,
    Integer,
    Table,
    column,
    func,
    insert,
    select,
    text,
    update,
    values,
)
from sqlalchemy.engine import make_url

from app.core.cache import invalidate_after_commit
from app.extensions import db
from app.models.articles import Article, ArticleCategory, ArticleTag
from app.models.categories import Category
from app.models.public_reads import PublicReadState
from app.models.publishers import Feed, Publisher
from app.models.stories import StoryCluster
from app.models.tags import Tag
from app.services.public_eligibility import eligible_article_ids
from app.services.stories import acquire_assignment_lock, decayed_score

ARTICLE_COUNT = 100_000
SEED = 410
logger = logging.getLogger(__name__)


def copy_rows(table: Table, rows: list[dict[str, Any]]) -> None:
    """Use the owning SQLAlchemy transaction; identifiers and values stay separate."""
    if not rows:
        return
    names = tuple(rows[0])
    command = sql.SQL("COPY {} ({}) FROM STDIN").format(
        sql.Identifier(table.name), sql.SQL(", ").join(sql.Identifier(name) for name in names)
    )
    driver = db.session.connection().connection.driver_connection
    with driver.cursor() as cursor, cursor.copy(command) as copying:
        for row in rows:
            copying.write_row(tuple(row[name] for name in names))


def require_disposable_database(uri: str, *, disposable: bool) -> None:
    url = make_url(uri)
    if (
        not disposable
        or url.query
        or url.drivername != "postgresql+psycopg"
        or url.port not in (None, 5432)
        or (url.database, url.username, url.host)
        != ("naijanews_benchmark", "naijanews_benchmark", "postgres-benchmark")
    ):
        raise RuntimeError(
            "Benchmark loading requires the standalone disposable benchmark database"
        )


def article_row(index: int, as_of: datetime) -> dict[str, Any]:
    story = (index - 1) // 5 + 1
    feed = (index * 17 + SEED) % 40 + 1
    publisher = (feed - 1) // 2 + 1
    visibility = "held" if index % 100 < 3 else "hidden" if index % 100 == 3 else "visible"
    url = f"https://publisher-{publisher - 1:02d}.example/news/{index}"
    title = f"Nigerian regional news event {story}: outlet {publisher} coverage {index}"
    # Independent deterministic predicates are recorded by the Phase 5 manifest.
    if index % 10 == 7:
        title += " economybench"
    if index % 1000 == 7:
        title += " selectivebench"
    if index % 20 == 7:
        title += " fuel subsidy"
    if index % 40 == 7:
        title += " petrol"
    if index % 100 == 17:
        title += " Ọ̀yọ́"
    return {
        "id": index,
        "publisher_id": publisher,
        "feed_id": feed,
        "story_cluster_id": story,
        "guid": f"synthetic-{index}",
        "url": url,
        "canonical_url": url,
        "url_hash": hashlib.sha256(url.encode()).hexdigest(),
        "content_hash": hashlib.sha256(title.encode()).hexdigest(),
        "title": title,
        "title_normalised": title.lower(),
        "summary": f"Synthetic short excerpt about event {story}. " * 5,
        "published_at": as_of - timedelta(seconds=(story * 37) % (7 * 86400) + index % 5 * 300),
        "fetched_at": as_of,
        "visibility": visibility,
        "duplicate_of_id": index - 1 if index % 50 == 0 else None,
    }


def load_fixture(app: Flask, *, disposable: bool, as_of: datetime) -> dict[str, Any]:
    require_disposable_database(str(app.config["SQLALCHEMY_DATABASE_URI"]), disposable=disposable)
    if as_of.utcoffset() is None:
        raise ValueError("Benchmark reference time must be timezone-aware")
    with app.app_context():
        actual = db.session.execute(select(func.current_database(), func.current_user())).one()
        if tuple(actual) != ("naijanews_benchmark", "naijanews_benchmark"):
            raise RuntimeError("Benchmark database identity does not match the disposable lab")
        if (
            any(
                db.session.execute(select(table).limit(1)).first() is not None
                for table in db.metadata.tables.values()
                if table.name != "public_read_state"
            )
            or db.session.scalar(select(PublicReadState.last_arrival_seq)) != 0
        ):
            raise RuntimeError(
                "Benchmark refuses nonempty databases; start a fresh disposable project"
            )
        acquire_assignment_lock()
        db.session.execute(
            insert(Category.__table__),
            [
                {
                    "id": i,
                    "slug": f"bench-cat-{i - 1:02d}",
                    "name": f"Category {i}",
                    "sort_order": i,
                    "keywords": [f"topic-{i}"],
                }
                for i in range(1, 11)
            ],
        )
        db.session.execute(
            insert(Tag.__table__),
            [
                {
                    "id": i,
                    "slug": f"bench-tag-{i - 1:03d}",
                    "name": f"Topic {i:03d}",
                    "kind": ("topic", "place", "person", "organisation")[i % 4],
                    "is_active": i % 25 != 0,
                }
                for i in range(1, 101)
            ],
        )
        db.session.execute(
            insert(Publisher.__table__),
            [
                {
                    "id": i,
                    "slug": f"bench-pub-{i - 1:02d}",
                    "name": f"Publisher {i:02d}",
                    "website_url": f"https://publisher-{i - 1:02d}.example",
                    "allowed_domains": [f"publisher-{i - 1:02d}.example"],
                    "is_active": i != 20,
                }
                for i in range(1, 21)
            ],
        )
        db.session.execute(
            insert(Feed.__table__),
            [
                {
                    "id": i,
                    "publisher_id": (i - 1) // 2 + 1,
                    "url": f"https://publisher-{(i - 1) // 2:02d}.example/feed/{i}",
                    "approval_status": "approved",
                    "is_active": i != 38,
                    "default_category_id": i % 10 + 1,
                }
                for i in range(1, 41)
            ],
        )
        stories = math.ceil(ARTICLE_COUNT / 5)
        copy_rows(
            StoryCluster.__table__,
            [
                {
                    "id": i,
                    "first_seen_at": as_of - timedelta(days=7),
                    "last_updated_at": as_of,
                    "primary_category_id": i % 10 + 1,
                }
                for i in range(1, stories + 1)
            ],
        )
        sequence = 0
        public_by_story: dict[int, list[dict[str, Any]]] = {}
        visibility: Counter[str] = Counter()
        for start in range(1, ARTICLE_COUNT + 1, 1000):
            rows, categories, tags = [], [], []
            for index in range(start, min(start + 1000, ARTICLE_COUNT + 1)):
                row = article_row(index, as_of)
                public = (
                    row["visibility"] == "visible"
                    and row["duplicate_of_id"] is None
                    and row["feed_id"] != 38
                    and row["publisher_id"] != 20
                )
                sequence += int(public)
                row["public_arrival_seq"] = sequence if public else None
                if public:
                    public_by_story.setdefault(row["story_cluster_id"], []).append(row)
                visibility[row["visibility"]] += 1
                rows.append(row)
                story = row["story_cluster_id"]
                for category in {story % 10 + 1, (story + 1) % 10 + 1}:
                    categories.append({"article_id": index, "category_id": category})
                for tag in {(story * 7) % 100 + 1, (index * 11) % 100 + 1, 1}:
                    tags.append({"article_id": index, "tag_id": tag})
            copy_rows(Article.__table__, rows)
            copy_rows(ArticleCategory.__table__, categories)
            copy_rows(ArticleTag.__table__, tags)
            if start % 20_000 == 1:
                logger.info(
                    "synthetic_load",
                    extra={
                        "loaded_articles": start + len(rows) - 1,
                        "total_articles": ARTICLE_COUNT,
                    },
                )
        repairs = []
        for story_id, members in public_by_story.items():
            publishers = len({m["publisher_id"] for m in members})
            updated = max(m["published_at"] for m in members)
            lead = min(members, key=lambda m: (m["published_at"], m["id"]))
            repairs.append(
                {
                    "story_key": story_id,
                    "lead_article_id": lead["id"],
                    "article_count": len(members),
                    "publisher_count": publishers,
                    "last_updated_at": updated,
                    "score": decayed_score(publishers, updated, as_of),
                }
            )
        for start in range(0, len(repairs), 1000):
            fields = [
                column("story_key", BigInteger),
                column("lead_article_id", BigInteger),
                column("article_count", Integer),
                column("publisher_count", Integer),
                column("last_updated_at", DateTime(timezone=True)),
                column("score", Float),
            ]
            batch = values(*fields, name="computed_stories").data(
                [
                    tuple(row[field.name] for field in fields)
                    for row in repairs[start : start + 1000]
                ]
            )
            db.session.execute(
                update(StoryCluster.__table__)
                .where(StoryCluster.id == batch.c.story_key)
                .values({field.name: batch.c[field.name] for field in fields[1:]})
            )
        db.session.execute(update(PublicReadState).values(last_arrival_seq=sequence))
        for model, maximum in (
            (Article, ARTICLE_COUNT),
            (Publisher, 20),
            (Feed, 40),
            (Category, 10),
            (Tag, 100),
            (StoryCluster, stories),
        ):
            db.session.execute(
                select(
                    func.setval(
                        func.pg_get_serial_sequence(model.__tablename__, "id"), maximum, True
                    )
                )
            )
        invalidate_after_commit(["global", "categories", "tags", "publishers", "tag_dictionary"])
        db.session.commit()
        # Finish maintenance before sampling, avoiding the first autovacuum and
        # pending GIN cleanup competing with the immutable read workload.
        with db.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
            connection.execute(text("VACUUM (ANALYZE)"))
        observed = db.session.scalar(
            select(func.count()).select_from(eligible_article_ids().subquery())
        )
        if observed != sequence:
            raise RuntimeError(
                "Synthetic public-arrival count disagrees with production eligibility"
            )
        return {
            "seed": SEED,
            "as_of": as_of.astimezone(UTC).isoformat(),
            "articles": ARTICLE_COUNT,
            "stories": stories,
            "publishers": 20,
            "feeds": 40,
            "categories": 10,
            "tags": 100,
            "article_categories": db.session.scalar(
                select(func.count()).select_from(ArticleCategory)
            ),
            "article_tags": db.session.scalar(select(func.count()).select_from(ArticleTag)),
            "public_articles": sequence,
            "visibility": dict(visibility),
            "inactive_publishers": 1,
            "inactive_feeds": 1,
            "inactive_tags": 4,
            "duplicates": ARTICLE_COUNT // 50,
            "model_state": "one committed synthetic transaction; VACUUM (ANALYZE) afterwards",
        }
