"""Article, ArticleCategory, ArticleTag, and ArticleFlag models."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import TimestampMixin

if TYPE_CHECKING:
    from app.models.categories import Category
    from app.models.media import Image
    from app.models.publishers import Feed, Publisher
    from app.models.stories import StoryCluster
    from app.models.tags import Tag


class Article(TimestampMixin, db.Model):  # type: ignore[name-defined]
    """Aggregated news headline metadata and excerpt."""

    __tablename__ = "articles"
    __table_args__ = (
        CheckConstraint("public_arrival_seq > 0", name="positive_arrival"),
        UniqueConstraint("feed_id", "guid", name="uq_articles_feed_id_guid"),
        Index("ix_articles_published_at_id", "published_at", "id"),
        Index("ix_articles_search_vector", "search_vector", postgresql_using="gin"),
        Index(
            "ix_articles_title_normalised_trgm",
            "title_normalised",
            postgresql_using="gin",
            postgresql_ops={"title_normalised": "gin_trgm_ops"},
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    publisher_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("publishers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    feed_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("feeds.id", ondelete="CASCADE"), nullable=False, index=True
    )
    public_arrival_seq: Mapped[int | None] = mapped_column(
        BigInteger, nullable=True, unique=True, index=True
    )

    guid: Mapped[str | None] = mapped_column(String(500), nullable=True)
    url: Mapped[str] = mapped_column(String(2000), nullable=False)
    canonical_url: Mapped[str] = mapped_column(String(2000), nullable=False)
    url_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    summary: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    # Keep vectors out of normal ORM reads/public projections; PostgreSQL owns all writes.
    search_vector: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed(
            "pg_catalog.setweight(pg_catalog.to_tsvector('pg_catalog.simple'::regconfig, "
            "public.search_fold_v1(title)), 'A') || "
            "pg_catalog.setweight(pg_catalog.to_tsvector('pg_catalog.simple'::regconfig, "
            "public.search_fold_v1(coalesce(summary, ''))), 'B')",
            persisted=True,
        ),
        nullable=False,
        deferred=True,
    )
    image_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("images.id", ondelete="SET NULL"), nullable=True, index=True
    )
    visibility: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="visible", index=True
    )
    hidden_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    duplicate_of_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("articles.id", ondelete="SET NULL"), nullable=True, index=True
    )
    author: Mapped[str | None] = mapped_column(String(255), nullable=True)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    story_cluster_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("story_clusters.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title_normalised: Mapped[str] = mapped_column(String(500), nullable=False)

    publisher: Mapped[Publisher] = relationship("Publisher", back_populates="articles")
    feed: Mapped[Feed] = relationship("Feed", back_populates="articles")
    image: Mapped[Image | None] = relationship("Image", back_populates="articles")
    story_cluster: Mapped[StoryCluster] = relationship(
        "StoryCluster", foreign_keys=[story_cluster_id], back_populates="articles"
    )
    article_categories: Mapped[list[ArticleCategory]] = relationship(
        "ArticleCategory", back_populates="article", cascade="all, delete-orphan"
    )
    article_tags: Mapped[list[ArticleTag]] = relationship(
        "ArticleTag", back_populates="article", cascade="all, delete-orphan"
    )
    flags: Mapped[list[ArticleFlag]] = relationship(
        "ArticleFlag", back_populates="article", cascade="all, delete-orphan"
    )


class ArticleCategory(db.Model):  # type: ignore[name-defined]
    """Association between an article and an editorial category."""

    __tablename__ = "article_categories"
    __table_args__ = (Index("ix_article_categories_category_article", "category_id", "article_id"),)

    article_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("articles.id", ondelete="CASCADE"), primary_key=True
    )
    category_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("categories.id", ondelete="CASCADE"), primary_key=True
    )
    source: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="feed"
    )  # feed | keyword | manual

    article: Mapped[Article] = relationship("Article", back_populates="article_categories")
    category: Mapped[Category] = relationship("Category")


class ArticleTag(db.Model):  # type: ignore[name-defined]
    """Association between an article and a tag."""

    __tablename__ = "article_tags"
    __table_args__ = (Index("ix_article_tags_tag_article", "tag_id", "article_id"),)

    article_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("articles.id", ondelete="CASCADE"), primary_key=True
    )
    tag_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True
    )
    source: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="alias_match"
    )  # alias_match | feed_category | manual

    article: Mapped[Article] = relationship("Article", back_populates="article_tags")
    tag: Mapped[Tag] = relationship("Tag")


class ArticleFlag(db.Model):  # type: ignore[name-defined]
    """Flags for soft review items (sponsored, spam, uncategorised, etc.)."""

    __tablename__ = "article_flags"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    article_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("articles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    flag: Mapped[str] = mapped_column(String(64), nullable=False)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    article: Mapped[Article] = relationship("Article", back_populates="flags")
