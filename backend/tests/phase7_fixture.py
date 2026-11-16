"""Fixture-only Phase 7 process entry points; never target the development database.

API, Celery and producer use the real application. Only publisher HTTP/DNS and
explicit failure cases are mocked. No routes or runtime settings are added.
"""

from __future__ import annotations

import argparse
import http.client
import json
from dataclasses import asdict
from datetime import UTC, datetime
from email.utils import format_datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch
from urllib.parse import urlsplit
from xml.sax.saxutils import escape

import respx
from celery.signals import before_task_publish
from flask import Flask
from sqlalchemy import event, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app import create_app
from app.config import ConfigError, DevelopmentConfig
from app.core import security
from app.core.revalidate import sign_revalidation
from app.extensions import db, redis_client
from app.ingestion.pipeline import run_pipeline
from app.models.articles import Article
from app.models.categories import Category
from app.models.publishers import Feed, Publisher
from app.models.tags import TagAlias
from tests.factories import create_category, create_feed, create_publisher, create_tag


def fixture_app() -> Flask:
    config = DevelopmentConfig.CELERY
    result = create_app(
        "development",
        overrides={
            "DEBUG": False,
            "CELERY": {
                **config,
                "beat_schedule": {
                    "recover-pending-revalidation": config["beat_schedule"][
                        "recover-pending-revalidation"
                    ]
                },
            },
        },
    )
    database = make_url(result.config["SQLALCHEMY_DATABASE_URI"])
    redis = urlsplit(result.config["REDIS_URL"])
    if (
        database.host != "postgres"
        or database.database != "phase7_refresh"
        or database.username != "phase7"
        or redis.hostname != "redis"
        or result.config["REVALIDATION_FRONTEND_ORIGIN"] != "http://frontend:3000"
    ):
        raise RuntimeError("Phase 7 fixtures require the standalone disposable refresh stack")
    assert result.config["RATELIMIT_ENABLED"] is True
    return result


app = fixture_app()
celery = app.extensions["celery"]
HOST = "phase7.publisher.example"
FEED_URL = f"https://{HOST}/feed.xml"


def state() -> dict[str, Any]:
    client = redis_client.client
    return {
        "articles": db.session.scalar(select(func.count()).select_from(Article)),
        "revision": db.session.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one(),
        "global_version": client.get("v:global"),
        "pending": client.hlen("revalidate:pending"),
        "due": client.zcard("revalidate:due"),
        "inflight": client.hlen("revalidate:inflight"),
        "scheduled": bool(client.exists("revalidate:scheduled")),
        "broker_messages": client.llen("celery"),
        "delivery_enabled": app.config["REVALIDATION_ENABLED"],
    }


def ingest(
    label: str,
    count: int,
    *,
    rollback: bool = False,
    lost_enqueue: bool = False,
    selected_feed_id: int | None = None,
    headline: str | None = None,
) -> dict[str, Any]:
    if not 1 <= count <= 30 or not label.replace("-", "").isalnum():
        raise ValueError("Invalid fixture batch")
    feed_id = selected_feed_id or db.session.scalar(select(Feed.id).where(Feed.url == FEED_URL))
    if feed_id is None:
        raise RuntimeError("Seed the disposable fixture before ingestion")
    feed_url = db.session.scalar(select(Feed.url).where(Feed.id == feed_id))
    assert feed_url is not None
    db.session.rollback()
    title = headline or f"Phase7 {label} independent public investment investigation"
    stamp = format_datetime(datetime.now(UTC), usegmt=True)
    items = "".join(
        f"<item><title>{escape(title)} {index}</title>"
        f"<link>https://{HOST}/{label}-{index}</link><guid>{label}-{index}</guid>"
        f"<pubDate>{stamp}</pubDate><description>Owned fixture report {escape(label)} "
        f"{index} about accountable public investment in Nigeria.</description></item>"
        for index in range(count)
    )
    template = Path(__file__).parent / "fixtures/feeds/phase7_refresh.xml"
    body = template.read_text(encoding="utf-8").format(items=items).encode()
    commits: list[dict[str, Any]] = []
    publications: list[str] = []

    def before_flush(session: Session, *_args: object) -> None:
        articles = [row for row in session.new if isinstance(row, Article)]
        if articles:
            session.info.setdefault("phase7_articles", []).extend(articles)

    def committed(session: Session) -> None:
        if session.get_nested_transaction() is None:
            articles = session.info.pop("phase7_articles", [])
            if articles:
                commits.append(
                    {
                        "at_ms": int(datetime.now(UTC).timestamp() * 1000),
                        "ids": [row.id for row in articles],
                    }
                )

    def force_rollback(session: Session) -> None:
        if (
            rollback
            and session.get_nested_transaction() is None
            and session.info.get("phase7_articles")
        ):
            raise RuntimeError("Owned fixture forces an article transaction rollback")

    def discarded(session: Session) -> None:
        # The observer must forget rolled-back objects just as the real intent
        # registrar does; later FetchRun log commits must not inherit them.
        if session.get_nested_transaction() is None:
            session.info.pop("phase7_articles", None)

    def publish(sender: str | None = None, **kwargs: object) -> None:
        if sender == "revalidation.flush_pending":
            publications.append(sender)

    def resolve(host: str, port: int) -> list[str]:
        if host != HOST:
            raise AssertionError("Publisher HTTP escaped the owned fixture")
        return ["93.184.216.34"]

    def broker_down(*_args: object) -> None:
        raise RuntimeError("Owned fixture simulates lost broker publication")

    event.listen(Session, "before_flush", before_flush)
    # Observe the actual outer commit before publication, without replacing hooks.
    event.listen(Session, "after_commit", committed, insert=True)
    event.listen(Session, "before_commit", force_rollback)
    event.listen(Session, "after_rollback", discarded)
    before_task_publish.connect(publish, weak=False)
    try:
        with (
            patch.object(security, "resolve_host", side_effect=resolve),
            respx.mock(assert_all_called=True, assert_all_mocked=True) as router,
            patch.dict(
                app.extensions, {"revalidation_schedule": broker_down} if lost_enqueue else {}
            ),
        ):
            router.get(feed_url).respond(
                200, content=body, headers={"Content-Type": "application/rss+xml"}
            )
            result = run_pipeline(feed_id)
        if rollback:
            assert result.items_failed == count and result.items_new == 0 and not commits
        else:
            assert result.items_new == count and result.items_failed == 0
            assert sum(len(commit["ids"]) for commit in commits) == count
        return {
            "pipeline": asdict(result),
            "commits": commits,
            "broker_publications": len(publications),
            "state": state(),
            "title": title,
        }
    finally:
        event.remove(Session, "before_flush", before_flush)
        event.remove(Session, "after_commit", committed)
        event.remove(Session, "before_commit", force_rollback)
        event.remove(Session, "after_rollback", discarded)
        before_task_publish.disconnect(publish)
        db.session.info.pop("phase7_articles", None)


def seed() -> dict[str, Any]:
    if db.session.scalar(select(func.count()).select_from(Publisher)):
        raise RuntimeError("Refusing an existing/nonempty fixture database")
    assert not app.config["REVALIDATION_ENABLED"]
    category = create_category(slug="politics", name="Politics", keywords=["politics"])
    publisher = create_publisher(
        slug="fixture-publisher",
        name="Owned fixture",
        website_url=f"https://{HOST}",
        allowed_domains=[HOST],
    )
    create_feed(
        publisher=publisher,
        url=FEED_URL,
        source_type="rss",
        default_category=category,
        approval_status="approved",
        is_active=True,
    )
    db.session.commit()
    return ingest("seed", 1)


def probe(mode: str) -> dict[str, Any]:
    packet = sign_revalidation(["articles"])
    headers = {
        "Content-Type": "application/json",
        "X-Revalidation-Timestamp": packet.timestamp,
        "X-Revalidation-Signature": packet.signature,
    }
    if mode == "unsigned":
        headers.pop("X-Revalidation-Signature")
    elif mode == "wrong":
        headers["X-Revalidation-Signature"] = "sha256=" + "0" * 64
    connection = http.client.HTTPConnection("frontend", 3000, timeout=5)
    try:
        connection.request("POST", "/internal/revalidate", body=packet.body, headers=headers)
        response = connection.getresponse()
        response.read(1024)
        return {"status": response.status}
    finally:
        connection.close()


def config_failures() -> dict[str, Any]:
    rejected = []
    for name, values in (
        ("short_secret", {"REVALIDATION_SECRET": "short"}),
        (
            "placeholder_secret",
            {"REVALIDATION_SECRET": "change-me-with-at-least-32-random-characters"},
        ),
        ("origin_path", {"REVALIDATION_FRONTEND_ORIGIN": "http://frontend:3000/elsewhere"}),
    ):
        try:
            create_app("development", overrides={"REVALIDATION_ENABLED": True, **values})
        except ConfigError:
            rejected.append(name)
    assert len(rejected) == 3
    return {"rejected": rejected}


def seed_public_acceptance() -> dict[str, Any]:
    """Bounded additional UI dataset, always through normal classified ingestion."""
    assert not app.config["REVALIDATION_ENABLED"]
    if db.session.scalar(select(Publisher.id).where(Publisher.slug == "coverage-0")):
        raise RuntimeError("Refusing an already populated public acceptance fixture")
    category = db.session.scalar(select(Category).where(Category.slug == "politics"))
    assert category is not None
    empty_category = create_category(slug="health", name="Health", keywords=["health"])
    tag = create_tag(slug="rail-audit", name="Rail audit", kind="topic")
    db.session.add(TagAlias(tag=tag, alias="consortium"))
    feeds = []
    for index in range(45):
        publisher = create_publisher(
            slug=f"coverage-{index}",
            name=f"Coverage outlet {index}",
            website_url=f"https://{HOST}/outlet-{index}",
            allowed_domains=[HOST],
        )
        feed = create_feed(
            publisher=publisher,
            url=f"https://{HOST}/coverage-feed-{index}.xml",
            default_category=category,
            source_type="rss",
            approval_status="approved",
            is_active=True,
        )
        feeds.append(feed.id)
    empty_slug = empty_category.slug
    db.session.commit()
    members = []
    for index, feed_id in enumerate(feeds):
        result = ingest(
            f"coverage-{index}",
            1,
            selected_feed_id=feed_id,
            headline=(
                "Abuja rail consortium publishes forensic financing ledger "
                "after parliamentary audit"
            ),
        )
        members.extend(result["commits"][0]["ids"])
    story_ids = set(
        db.session.scalars(select(Article.story_cluster_id).where(Article.id.in_(members)))
    )
    assert len(story_ids) == 1, "Coverage fixture failed to form one normal story"
    story_id = story_ids.pop()
    db.session.rollback()
    ingest("acceptance-latest-one", 30)
    ingest("acceptance-latest-two", 30)
    unicode_report = ingest(
        "unicode-report",
        1,
        headline="Ọ̀yọ́ independent reviews ₦aira funding — long Nigerian headline "
        + "accountability " * 12,
    )
    # Later fixtures must not accidentally change the coverage traversal under
    # test. Assert the final stored membership rather than reporting seed intent.
    coverage_members = db.session.scalar(
        select(func.count()).select_from(Article).where(Article.story_cluster_id == story_id)
    )
    assert coverage_members == len(members) == 45
    db.session.rollback()
    assert probe("valid")["status"] == 204
    return {
        "story_id": story_id,
        "article_id": members[0],
        "unicode_article_id": unicode_report["commits"][0]["ids"][0],
        "publisher_slug": "fixture-publisher",
        "coverage_publisher_slug": "coverage-0",
        "tag_slug": "rail-audit",
        "empty_category_slug": empty_slug,
        "coverage_members": coverage_members,
        "state": state(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command", choices=["seed", "ingest", "state", "probe", "config", "gates", "seed-public"]
    )
    parser.add_argument("--label", default="live-arrival")
    parser.add_argument("--count", type=int, default=1)
    parser.add_argument("--mode", choices=["valid", "wrong", "unsigned"], default="valid")
    parser.add_argument("--rollback", action="store_true")
    parser.add_argument("--lost-enqueue", action="store_true")
    args = parser.parse_args()
    with app.app_context():
        if args.command == "seed":
            result = seed()
        elif args.command == "ingest":
            result = ingest(
                args.label, args.count, rollback=args.rollback, lost_enqueue=args.lost_enqueue
            )
        elif args.command == "state":
            result = state()
        elif args.command == "probe":
            result = probe(args.mode)
        elif args.command == "gates":
            result = {
                "unsigned": probe("unsigned")["status"],
                "wrong": probe("wrong")["status"],
                "valid": probe("valid")["status"],
                "configuration": config_failures(),
            }
        elif args.command == "seed-public":
            result = seed_public_acceptance()
        else:
            result = config_failures()
        print("PHASE7_RESULT " + json.dumps(result))


if __name__ == "__main__":
    main()
