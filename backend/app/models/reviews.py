"""Ingestion review persistence; admin actors are linked in the admin phase."""

from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, DateTime, Identity, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db


# Flask-SQLAlchemy creates db.Model dynamically; mypy cannot resolve it as a name.
class ReviewItem(db.Model):  # type: ignore[name-defined]
    """An idempotent open review for one ingestion entity, without admin logic."""

    __tablename__ = "review_items"
    __table_args__ = (
        Index(
            "uq_review_items_open_entity",
            "type",
            "entity_type",
            "entity_id",
            unique=True,
            postgresql_where=(db.column("status") == "open"),
        ),
        CheckConstraint("status IN ('open', 'resolved', 'dismissed')", name="status_valid"),
        CheckConstraint(
            "type IN ('source_approval', 'feed_auto_disabled', 'article_flag', "
            "'cluster_suggestion', 'large_cluster', 'unmapped_category', 'removal_request')",
            name="type_valid",
        ),
        CheckConstraint("entity_id > 0", name="entity_id_positive"),
        CheckConstraint("priority >= 0", name="priority_nonnegative"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    reason: Mapped[str] = mapped_column(String(1000), nullable=False)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="open", index=True
    )
    assigned_to_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    resolved_by_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    resolution: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
