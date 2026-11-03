"""StoryCluster and ClusterDecision models."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Integer,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import TimestampMixin

if TYPE_CHECKING:
    from app.models.articles import Article
    from app.models.categories import Category


class StoryCluster(TimestampMixin, db.Model):  # type: ignore[name-defined]
    """Cluster of articles from multiple outlets reporting on the same event."""

    __tablename__ = "story_clusters"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    lead_article_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "articles.id",
            use_alter=True,
            name="fk_story_clusters_lead_article_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    article_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    publisher_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    primary_category_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("categories.id", ondelete="SET NULL"), nullable=True, index=True
    )
    score: Mapped[float] = mapped_column(Float, nullable=False, server_default="0.0", index=True)
    is_locked: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")

    articles: Mapped[list[Article]] = relationship(
        "Article", foreign_keys="Article.story_cluster_id", back_populates="story_cluster"
    )
    lead_article: Mapped[Article | None] = relationship(
        "Article", foreign_keys=[lead_article_id], post_update=True
    )
    primary_category: Mapped[Category | None] = relationship("Category")


class ClusterDecision(db.Model):  # type: ignore[name-defined]
    """Records an editorial decision that two clusters are distinct (never suggest merge)."""

    __tablename__ = "cluster_decisions"

    cluster_a_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("story_clusters.id", ondelete="CASCADE"), primary_key=True
    )
    cluster_b_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("story_clusters.id", ondelete="CASCADE"), primary_key=True
    )
    decision: Mapped[str] = mapped_column(String(32), nullable=False, server_default="distinct")
    decided_by_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
