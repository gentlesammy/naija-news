"""Resolve affected story members into scalar cache dependencies before commit."""

from app.extensions import db
from app.models.articles import Article, ArticleCategory, ArticleTag
from app.models.categories import Category
from app.models.publishers import Publisher
from app.models.tags import Tag


def cluster_scopes(cluster_id: int) -> set[str]:
    scopes = {"global", f"story:{cluster_id}"}
    categories = db.session.execute(
        db.select(Category.slug)
        .join(ArticleCategory, ArticleCategory.category_id == Category.id)
        .join(Article, Article.id == ArticleCategory.article_id)
        .where(Article.story_cluster_id == cluster_id)
    ).scalars()
    scopes.update(f"category:{slug}" for slug in categories)
    tags = db.session.execute(
        db.select(Tag.slug)
        .join(ArticleTag, ArticleTag.tag_id == Tag.id)
        .join(Article, Article.id == ArticleTag.article_id)
        .where(Article.story_cluster_id == cluster_id)
    ).scalars()
    scopes.update(f"tag:{slug}" for slug in tags)
    publishers = db.session.execute(
        db.select(Publisher.slug)
        .join(Article, Article.publisher_id == Publisher.id)
        .where(Article.story_cluster_id == cluster_id)
    ).scalars()
    scopes.update(f"publisher:{slug}" for slug in publishers)
    return scopes
