"""Category and CategoryMapping models."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import TimestampMixin


class Category(TimestampMixin, db.Model):  # type: ignore[name-defined]
    """Top-level editorial category taxonomy (e.g. Politics, Business)."""

    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    keywords: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False, server_default="{}")

    mappings: Mapped[list[CategoryMapping]] = relationship(
        "CategoryMapping", back_populates="category"
    )


class CategoryMapping(db.Model):  # type: ignore[name-defined]
    """Maps publisher/feed raw categories to our taxonomy."""

    __tablename__ = "category_mappings"
    __table_args__ = (
        UniqueConstraint(
            "scope",
            "scope_id",
            "source_label_normalised",
            name="uq_category_mappings_scope_label",
            postgresql_nulls_not_distinct=True,
        ),
        CheckConstraint(
            "(scope = 'global' AND scope_id IS NULL) OR "
            "(scope IN ('publisher', 'feed') AND scope_id IS NOT NULL AND scope_id > 0)",
            name="scope_valid",
        ),
        CheckConstraint(
            "(is_ignored AND category_id IS NULL) OR (NOT is_ignored AND category_id IS NOT NULL)",
            name="target_valid",
        ),
        CheckConstraint("length(trim(source_label_normalised)) > 0", name="label_nonempty"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    scope: Mapped[str] = mapped_column(String(32), nullable=False)  # global | publisher | feed
    scope_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    source_label_normalised: Mapped[str] = mapped_column(String(100), nullable=False)
    category_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("categories.id", ondelete="RESTRICT"), nullable=True
    )
    is_ignored: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    created_by_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    category: Mapped[Category | None] = relationship("Category", back_populates="mappings")


# Flask-SQLAlchemy creates db.Model dynamically; mypy cannot resolve it as a name.
class UnmappedLabelObservation(db.Model):  # type: ignore[name-defined]
    """One article/label/day observation; replay is unique, retention is 30 days."""

    __tablename__ = "unmapped_label_observations"
    __table_args__ = (
        UniqueConstraint(
            "feed_id",
            "source_label_normalised",
            "article_url_hash",
            "observed_day",
            name="uq_unmapped_label_article_day",
        ),
        CheckConstraint("length(trim(source_label_normalised)) > 0", name="label_nonempty"),
        CheckConstraint("article_url_hash ~ '^[0-9a-f]{64}$'", name="url_hash_valid"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    feed_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("feeds.id", ondelete="CASCADE"), nullable=False
    )
    source_label_normalised: Mapped[str] = mapped_column(String(100), nullable=False)
    article_url_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    observed_day: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    sample_title: Mapped[str | None] = mapped_column(String(500), nullable=True)
