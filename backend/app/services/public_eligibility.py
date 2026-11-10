"""One SQL eligibility policy for public reads and story aggregate writers."""

from datetime import datetime

from sqlalchemy import Select, select

from app.models.articles import Article, ArticleCategory, ArticleTag
from app.models.publishers import Feed, Publisher
from app.models.tags import Tag


def eligible_article_ids(
    *,
    category_id: int | None = None,
    tag_id: int | None = None,
    publisher_id: int | None = None,
    since: datetime | None = None,
) -> Select[int]:
    query = (
        select(Article.id)
        .join(Feed, Feed.id == Article.feed_id)
        .join(Publisher, Publisher.id == Article.publisher_id)
        .where(
            Article.visibility == "visible",
            Article.duplicate_of_id.is_(None),
            Feed.is_active.is_(True),
            Publisher.is_active.is_(True),
            Feed.publisher_id == Article.publisher_id,
        )
    )
    if category_id is not None:
        query = query.where(
            select(ArticleCategory.article_id)
            .where(
                ArticleCategory.article_id == Article.id,
                ArticleCategory.category_id == category_id,
            )
            .exists()
        )
    if tag_id is not None:
        query = query.where(
            select(ArticleTag.article_id)
            .join(Tag)
            .where(
                ArticleTag.article_id == Article.id,
                ArticleTag.tag_id == tag_id,
                Tag.is_active.is_(True),
            )
            .exists()
        )
    if publisher_id is not None:
        query = query.where(Article.publisher_id == publisher_id)
    if since is not None:
        if since.utcoffset() is None:
            raise ValueError("Publication filter must be timezone-aware")
        query = query.where(Article.published_at >= since)
    return query
