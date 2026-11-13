"""Publisher, Feed, FetchRun, and RejectedItem models."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import TimestampMixin

if TYPE_CHECKING:
    from app.models.articles import Article
    from app.models.categories import Category


class Publisher(TimestampMixin, db.Model):  # type: ignore[name-defined]
    """News publisher outlet (e.g. Punch, Vanguard)."""

    __tablename__ = "publishers"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    website_url: Mapped[str] = mapped_column(String(500), nullable=False)
    logo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    allowed_domains: Mapped[list[str]] = mapped_column(
        ARRAY(String), nullable=False, server_default="{}"
    )
    country: Mapped[str] = mapped_column(String(2), nullable=False, server_default="NG")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")

    __table_args__ = (
        Index(
            "ix_publishers_name_search_trgm",
            # Match PostgreSQL's deparsed expression for reliable Alembic drift
            # checks. The migration binds the public function explicitly.
            func.lower(func.search_fold_v1(name).collate("C")).label("name_search"),
            postgresql_using="gin",
            postgresql_ops={"name_search": "public.gin_trgm_ops"},
        ),
    )

    feeds: Mapped[list[Feed]] = relationship(
        "Feed", back_populates="publisher", cascade="all, delete-orphan"
    )
    articles: Mapped[list[Article]] = relationship("Article", back_populates="publisher")


class Feed(TimestampMixin, db.Model):  # type: ignore[name-defined]
    """RSS, Atom, or news sitemap source belonging to a publisher."""

    __tablename__ = "feeds"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    publisher_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("publishers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, server_default="rss")
    url: Mapped[str] = mapped_column(String(1000), unique=True, nullable=False)
    approval_status: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="pending"
    )
    approved_by_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    default_category_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("categories.id", ondelete="SET NULL"), nullable=True, index=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    fetch_interval_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="600"
    )
    etag: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_modified: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_fetch_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    publisher: Mapped[Publisher] = relationship("Publisher", back_populates="feeds")
    default_category: Mapped[Category | None] = relationship("Category")
    fetch_runs: Mapped[list[FetchRun]] = relationship(
        "FetchRun", back_populates="feed", cascade="all, delete-orphan"
    )
    rejected_items: Mapped[list[RejectedItem]] = relationship(
        "RejectedItem", back_populates="feed", cascade="all, delete-orphan"
    )
    articles: Mapped[list[Article]] = relationship("Article", back_populates="feed")


class FetchRun(db.Model):  # type: ignore[name-defined]
    """Log of a feed fetch attempt. Retained for 30 days."""

    __tablename__ = "fetch_runs"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    feed_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("feeds.id", ondelete="CASCADE"), nullable=False, index=True
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    items_seen: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    items_new: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    feed: Mapped[Feed] = relationship("Feed", back_populates="fetch_runs")


class RejectedItem(db.Model):  # type: ignore[name-defined]
    """Log of an item rejected during feed parsing or validation. Retained for 30 days."""

    __tablename__ = "rejected_items"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    feed_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("feeds.id", ondelete="CASCADE"), nullable=False, index=True
    )
    fetch_run_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("fetch_runs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    reason: Mapped[str] = mapped_column(String(64), nullable=False)
    raw_url: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    raw_title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    feed: Mapped[Feed] = relationship("Feed", back_populates="rejected_items")
    fetch_run: Mapped[FetchRun | None] = relationship("FetchRun")
