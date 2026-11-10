"""Durable generation and transactional arrival counter for public reads."""

from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, SmallInteger, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db


class PublicReadState(db.Model):  # type: ignore[name-defined]
    __tablename__ = "public_read_state"
    __table_args__ = (
        CheckConstraint("id = 1", name="singleton"),
        CheckConstraint("last_arrival_seq >= 0", name="nonnegative_arrival"),
    )

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    generation: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    last_arrival_seq: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
