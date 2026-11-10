"""Bounded read-only scalar projections; no ORM instances escape to serializers."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import case, func, select

from app.errors import NotFound, ServiceUnavailable, ValidationFailed
from app.extensions import db
from app.models.articles import Article, ArticleCategory, ArticleTag
from app.models.categories import Category
from app.models.publishers import Publisher
from app.models.stories import StoryCluster
from app.models.tags import Tag
from app.services.public_eligibility import eligible_article_ids
from app.services.stories import decayed_score


@dataclass(frozen=True)
class CategoryView:
    id: int
    slug: str
    name: str


@dataclass(frozen=True)
class TagView(CategoryView):
    kind: str


@dataclass(frozen=True)
class PublisherView(CategoryView):
    website_url: str


@dataclass(frozen=True)
class ArticleView:
    id: int
    title: str
    summary: str | None
    url: str
    published_at: datetime
    publisher: PublisherView
    categories: tuple[CategoryView, ...]
    tags: tuple[TagView, ...]
    story_id: int
    image: None = None


@dataclass(frozen=True)
class StoryView:
    id: int
    lead_article: ArticleView
    publisher_count: int
    score: float
    last_updated_at: datetime
    other_outlets: tuple[PublisherView, ...]


def _ids(values: Sequence[int]) -> tuple[int, ...]:
    if len(values) > 100 or any(type(v) is not int or v <= 0 or v >= 2**63 for v in values):
        raise ValidationFailed("A public projection accepts at most 100 positive IDs.")
    return tuple(dict.fromkeys(values))


def project_articles(article_ids: Sequence[int]) -> tuple[ArticleView, ...]:
    ids = _ids(article_ids)
    if not ids:
        return ()
    with db.session.no_autoflush:
        rows = db.session.execute(
            select(
                Article.id,
                Article.title,
                Article.summary,
                Article.url,
                Article.published_at,
                Article.story_cluster_id,
                Publisher.id.label("publisher_id"),
                Publisher.slug,
                Publisher.name,
                Publisher.website_url,
            )
            .join(Publisher, Publisher.id == Article.publisher_id)
            .where(
                Article.id.in_(ids),
                Article.id.in_(eligible_article_ids()),
            )
        ).all()
        visible = [row.id for row in rows]
        if not visible:
            return ()
        # A 101st association is an explicit capacity error, never silent truncation.
        categories = (
            select(
                ArticleCategory.article_id,
                Category.id,
                Category.slug,
                Category.name,
                func.row_number()
                .over(
                    partition_by=ArticleCategory.article_id,
                    order_by=(Category.sort_order, Category.slug, Category.id),
                )
                .label("ordinal"),
            )
            .join(Category)
            .where(ArticleCategory.article_id.in_(visible))
            .subquery()
        )
        tags = (
            select(
                ArticleTag.article_id,
                Tag.id,
                Tag.slug,
                Tag.name,
                Tag.kind,
                func.row_number()
                .over(partition_by=ArticleTag.article_id, order_by=(Tag.name, Tag.slug, Tag.id))
                .label("ordinal"),
            )
            .join(Tag)
            .where(ArticleTag.article_id.in_(visible), Tag.is_active.is_(True))
            .subquery()
        )
        category_map: dict[int, list[CategoryView]] = {i: [] for i in visible}
        tag_map: dict[int, list[TagView]] = {i: [] for i in visible}
        for row in db.session.execute(
            select(categories)
            .where(categories.c.ordinal <= 101)
            .order_by(categories.c.article_id, categories.c.ordinal)
        ):
            if row.ordinal > 100:
                raise ServiceUnavailable("Public category projection exceeds its capacity.")
            category_map[row.article_id].append(CategoryView(row.id, row.slug, row.name))
        for row in db.session.execute(
            select(tags).where(tags.c.ordinal <= 101).order_by(tags.c.article_id, tags.c.ordinal)
        ):
            if row.ordinal > 100:
                raise ServiceUnavailable("Public tag projection exceeds its capacity.")
            tag_map[row.article_id].append(TagView(row.id, row.slug, row.name, row.kind))
        result = {
            row.id: ArticleView(
                row.id,
                row.title,
                row.summary,
                row.url,
                row.published_at,
                PublisherView(row.publisher_id, row.slug, row.name, row.website_url),
                tuple(category_map[row.id]),
                tuple(tag_map[row.id]),
                row.story_cluster_id,
            )
            for row in rows
        }
        return tuple(result[i] for i in ids if i in result)


def get_public_article(article_id: int) -> ArticleView:
    results = project_articles([article_id])
    if not results:
        raise NotFound("Article not found.")
    return results[0]


def project_stories(story_ids: Sequence[int], *, reference_time: datetime) -> tuple[StoryView, ...]:
    ids = _ids(story_ids)
    if reference_time.utcoffset() is None:
        raise ValidationFailed("Story reference time must be timezone-aware.")
    if not ids:
        return ()
    with db.session.no_autoflush:
        members = (
            select(
                Article.id,
                Article.story_cluster_id,
                Article.publisher_id,
                Article.published_at,
                func.row_number()
                .over(
                    partition_by=Article.story_cluster_id,
                    order_by=(
                        case(
                            (
                                StoryCluster.is_locked.is_(True)
                                & (StoryCluster.lead_article_id == Article.id),
                                0,
                            ),
                            else_=1,
                        ),
                        Article.image_id.is_not(None).desc(),
                        func.coalesce(func.length(func.trim(Article.summary)) > 0, False).desc(),
                        Article.published_at,
                        Article.id,
                    ),
                )
                .label("lead_rank"),
            )
            .join(StoryCluster, StoryCluster.id == Article.story_cluster_id)
            .where(
                Article.story_cluster_id.in_(ids),
                Article.id.in_(eligible_article_ids()),
            )
            .cte("public_members")
        )
        aggregates = (
            select(
                members.c.story_cluster_id,
                func.count(func.distinct(members.c.publisher_id)).label("publisher_count"),
                func.max(members.c.published_at).label("updated_at"),
            )
            .group_by(members.c.story_cluster_id)
            .subquery()
        )
        leads = members.alias("public_leads")
        rows = db.session.execute(
            select(
                aggregates,
                leads.c.id.label("lead_id"),
                leads.c.publisher_id.label("lead_publisher"),
            ).join(
                leads,
                (leads.c.story_cluster_id == aggregates.c.story_cluster_id)
                & (leads.c.lead_rank == 1),
            )
        ).all()
        if not rows:
            return ()
        articles = {a.id: a for a in project_articles([r.lead_id for r in rows])}
        distinct_outlets = (
            select(
                members.c.story_cluster_id,
                Publisher.id,
                Publisher.slug,
                Publisher.name,
                Publisher.website_url,
            )
            .join(Publisher, Publisher.id == members.c.publisher_id)
            .join(
                leads,
                (leads.c.story_cluster_id == members.c.story_cluster_id) & (leads.c.lead_rank == 1),
            )
            .where(Publisher.id != leads.c.publisher_id)
            .distinct()
            .subquery()
        )
        outlets = select(
            distinct_outlets,
            func.row_number()
            .over(
                partition_by=distinct_outlets.c.story_cluster_id,
                order_by=(func.lower(distinct_outlets.c.name), distinct_outlets.c.id),
            )
            .label("ordinal"),
        ).subquery()
        by_story: dict[int, list[PublisherView]] = {r.story_cluster_id: [] for r in rows}
        for row in db.session.execute(
            select(outlets)
            .where(outlets.c.ordinal <= 3)
            .order_by(outlets.c.story_cluster_id, outlets.c.ordinal)
        ):
            by_story[row.story_cluster_id].append(
                PublisherView(row.id, row.slug, row.name, row.website_url)
            )
        result = {
            r.story_cluster_id: StoryView(
                r.story_cluster_id,
                articles[r.lead_id],
                r.publisher_count,
                decayed_score(r.publisher_count, r.updated_at, reference_time),
                r.updated_at,
                tuple(by_story[r.story_cluster_id]),
            )
            for r in rows
            if r.lead_id in articles
        }
        return tuple(result[i] for i in ids if i in result)


def get_public_story(story_id: int, *, reference_time: datetime) -> StoryView:
    results = project_stories([story_id], reference_time=reference_time)
    if not results:
        raise NotFound("Story not found.")
    return results[0]


def get_public_tag(slug: str) -> TagView:
    with db.session.no_autoflush:
        row = db.session.execute(
            select(Tag.id, Tag.slug, Tag.name, Tag.kind).where(
                Tag.slug == slug, Tag.is_active.is_(True)
            )
        ).one_or_none()
        if row is None:
            raise NotFound("Tag not found.")
        return TagView(*row)


def get_public_publisher(slug: str) -> PublisherView:
    with db.session.no_autoflush:
        row = db.session.execute(
            select(Publisher.id, Publisher.slug, Publisher.name, Publisher.website_url).where(
                Publisher.slug == slug, Publisher.is_active.is_(True)
            )
        ).one_or_none()
        if row is None:
            raise NotFound("Publisher not found.")
        return PublisherView(*row)
