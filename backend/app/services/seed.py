"""Idempotent, insert-only database seeding service."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, cast

import yaml

from app.extensions import db
from app.models.categories import Category
from app.models.publishers import Feed, Publisher
from app.models.tags import Tag, TagAlias

logger = logging.getLogger(__name__)

_DEFAULT_SEEDS_DIR = Path(__file__).resolve().parent.parent.parent / "seeds"


def _load_yaml(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise FileNotFoundError(f"Seed file not found: {path}")
    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, list):
        raise ValueError(f"Expected YAML list in {path}, got {type(data).__name__}")
    return cast(list[dict[str, Any]], data)


def seed_categories(path: Path | None = None) -> int:
    """Insert missing launch categories. Never overwrites existing rows."""
    file_path = path or (_DEFAULT_SEEDS_DIR / "categories.yaml")
    items = _load_yaml(file_path)
    created = 0

    existing_slugs = set(db.session.execute(db.select(Category.slug)).scalars().all())

    for item in items:
        slug = str(item["slug"])
        if slug in existing_slugs:
            continue
        category = Category(
            slug=slug,
            name=str(item["name"]),
            sort_order=int(item.get("sort_order", 0)),
            keywords=[str(k) for k in item.get("keywords", [])],
        )
        db.session.add(category)
        existing_slugs.add(slug)
        created += 1

    logger.info("seed_categories_completed", extra={"created_count": created})
    return created


def seed_tags_and_aliases(path: Path | None = None) -> tuple[int, int]:
    """Insert missing tags and aliases. Never overwrites existing rows."""
    file_path = path or (_DEFAULT_SEEDS_DIR / "tags.yaml")
    items = _load_yaml(file_path)
    created_tags = 0
    created_aliases = 0

    existing_tag_slugs = set(db.session.execute(db.select(Tag.slug)).scalars().all())
    existing_aliases = set(db.session.execute(db.select(TagAlias.alias)).scalars().all())

    # Build a slug -> Tag map for linking aliases
    tag_map: dict[str, Tag] = {
        t.slug: t for t in db.session.execute(db.select(Tag)).scalars().all()
    }

    for item in items:
        slug = str(item["slug"])
        tag = tag_map.get(slug)
        if tag is None and slug not in existing_tag_slugs:
            tag = Tag(
                slug=slug,
                name=str(item["name"]),
                kind=str(item.get("kind", "topic")),
            )
            db.session.add(tag)
            tag_map[slug] = tag
            existing_tag_slugs.add(slug)
            created_tags += 1

        if tag is not None:
            for raw_alias in item.get("aliases", []):
                alias_clean = str(raw_alias).strip().lower()
                if alias_clean and alias_clean not in existing_aliases:
                    tag_alias = TagAlias(tag=tag, alias=alias_clean)
                    db.session.add(tag_alias)
                    existing_aliases.add(alias_clean)
                    created_aliases += 1

    logger.info(
        "seed_tags_completed",
        extra={"created_tags": created_tags, "created_aliases": created_aliases},
    )
    return created_tags, created_aliases


def seed_publishers_and_feeds(path: Path | None = None) -> tuple[int, int]:
    """Insert missing publishers and approved launch feeds. Never overwrites existing rows."""
    file_path = path or (_DEFAULT_SEEDS_DIR / "publishers.yaml")
    items = _load_yaml(file_path)
    created_publishers = 0
    created_feeds = 0

    category_map = {c.slug: c for c in db.session.execute(db.select(Category)).scalars().all()}
    existing_pub_slugs = set(db.session.execute(db.select(Publisher.slug)).scalars().all())
    existing_feed_urls = set(db.session.execute(db.select(Feed.url)).scalars().all())
    pub_map: dict[str, Publisher] = {
        p.slug: p for p in db.session.execute(db.select(Publisher)).scalars().all()
    }

    for item in items:
        slug = str(item["slug"])
        publisher = pub_map.get(slug)
        if publisher is None and slug not in existing_pub_slugs:
            publisher = Publisher(
                slug=slug,
                name=str(item["name"]),
                website_url=str(item["website_url"]),
                logo_url=item.get("logo_url"),
                allowed_domains=[str(d) for d in item.get("allowed_domains", [])],
                country=str(item.get("country", "NG")),
                is_active=True,
            )
            db.session.add(publisher)
            pub_map[slug] = publisher
            existing_pub_slugs.add(slug)
            created_publishers += 1

        if publisher is not None:
            for feed_data in item.get("feeds", []):
                feed_url = str(feed_data["url"]).strip()
                if feed_url and feed_url not in existing_feed_urls:
                    cat_slug = feed_data.get("default_category_slug")
                    default_cat = category_map.get(cat_slug) if cat_slug else None
                    feed = Feed(
                        publisher=publisher,
                        url=feed_url,
                        source_type=str(feed_data.get("source_type", "rss")),
                        approval_status="approved",
                        default_category=default_cat,
                        fetch_interval_seconds=int(feed_data.get("fetch_interval_seconds", 600)),
                        is_active=True,
                    )
                    db.session.add(feed)
                    existing_feed_urls.add(feed_url)
                    created_feeds += 1

    logger.info(
        "seed_publishers_completed",
        extra={"created_publishers": created_publishers, "created_feeds": created_feeds},
    )
    return created_publishers, created_feeds


def seed_all(*, seeds_dir: Path | None = None, dry_run: bool = False) -> dict[str, int]:
    """Execute all seeding routines within a single transaction. Idempotent and insert-only."""
    base_dir = seeds_dir or _DEFAULT_SEEDS_DIR
    cat_count = seed_categories(base_dir / "categories.yaml")
    tag_count, alias_count = seed_tags_and_aliases(base_dir / "tags.yaml")
    pub_count, feed_count = seed_publishers_and_feeds(base_dir / "publishers.yaml")

    if dry_run:
        db.session.rollback()
        logger.info("seed_all_dry_run_completed")
    else:
        db.session.commit()
        logger.info("seed_all_committed")

    return {
        "categories": cat_count,
        "tags": tag_count,
        "tag_aliases": alias_count,
        "publishers": pub_count,
        "feeds": feed_count,
    }
