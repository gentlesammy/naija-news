"""First-publication allocation under the existing transaction writer lock."""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import case, select, update

from app.errors import ServiceUnavailable, ValidationFailed
from app.extensions import db
from app.models.articles import Article
from app.models.public_reads import PublicReadState
from app.services.public_eligibility import eligible_article_ids
from app.services.stories import acquire_assignment_lock


@dataclass(frozen=True)
class ReadState:
    generation: str
    watermark: int


def read_state() -> ReadState:
    with db.session.no_autoflush:
        row = db.session.execute(
            select(PublicReadState.generation, PublicReadState.last_arrival_seq).where(
                PublicReadState.id == 1
            )
        ).one_or_none()
        if row is None:
            raise ServiceUnavailable("Public read migration has not been applied.")
        return ReadState(row.generation.hex, row.last_arrival_seq)


def register_public_arrivals(article_ids: Sequence[int]) -> None:
    """Owning writer must lock before row changes; this helper never commits.

    Future approval/source activation writers must call this after flushing their
    eligibility changes and before their outer commit. Re-enabling retains history.
    """
    if len(article_ids) > 1000:
        raise ValidationFailed("Publish at most 1000 articles per transaction batch.")
    acquire_assignment_lock()
    with db.session.no_autoflush:
        ids = list(
            db.session.execute(
                select(Article.id)
                .where(
                    Article.id.in_(article_ids),
                    Article.id.in_(eligible_article_ids()),
                    Article.public_arrival_seq.is_(None),
                )
                .order_by(Article.published_at, Article.id)
            ).scalars()
        )
        if not ids:
            return
        end = db.session.execute(
            update(PublicReadState)
            .where(
                PublicReadState.id == 1,
                PublicReadState.last_arrival_seq <= (2**63 - 1) - len(ids),
            )
            .values(last_arrival_seq=PublicReadState.last_arrival_seq + len(ids))
            .returning(PublicReadState.last_arrival_seq)
        ).scalar_one_or_none()
        if end is None:
            raise ServiceUnavailable("Public arrival counter is unavailable or exhausted.")
        values = {article_id: end - len(ids) + index + 1 for index, article_id in enumerate(ids)}
        db.session.execute(
            update(Article)
            .where(Article.id.in_(ids))
            .values(
                public_arrival_seq=case(values, value=Article.id),
            )
            .execution_options(synchronize_session=False)
        )
