"""Tag and TagAlias models."""

from __future__ import annotations

from sqlalchemy import BigInteger, Boolean, ForeignKey, Identity, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import TimestampMixin


class Tag(TimestampMixin, db.Model):  # type: ignore[name-defined]
    """Fine-grained entity tag (e.g. Tinubu, CBN, Lagos, Fuel subsidy)."""

    __tablename__ = "tags"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    kind: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # person | place | organisation | topic
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")

    aliases: Mapped[list[TagAlias]] = relationship(
        "TagAlias", back_populates="tag", cascade="all, delete-orphan"
    )


class TagAlias(db.Model):  # type: ignore[name-defined]
    """Alias for dictionary-based text matching to a canonical Tag."""

    __tablename__ = "tag_aliases"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tag_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tags.id", ondelete="CASCADE"), nullable=False, index=True
    )
    alias: Mapped[str] = mapped_column(String(150), unique=True, nullable=False)
    is_acronym: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    is_ambiguous: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")

    tag: Mapped[Tag] = relationship("Tag", back_populates="aliases")
