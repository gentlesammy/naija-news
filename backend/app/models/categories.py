"""Category and CategoryMapping models."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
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
            "scope", "scope_id", "source_label_normalised", name="uq_category_mappings_scope_label"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    scope: Mapped[str] = mapped_column(String(32), nullable=False)  # global | publisher | feed
    scope_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    source_label_normalised: Mapped[str] = mapped_column(String(100), nullable=False)
    category_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("categories.id", ondelete="SET NULL"), nullable=True
    )
    is_ignored: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    created_by_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    category: Mapped[Category | None] = relationship("Category", back_populates="mappings")
