"""Ingestion review helpers. The caller owns locking and the outer transaction."""

from typing import Any

from sqlalchemy import func, or_
from sqlalchemy.dialects.postgresql import insert

from app.errors import ValidationFailed
from app.extensions import db
from app.models.reviews import ReviewItem
from app.models.stories import ClusterDecision


def raise_item(
    review_type: str,
    entity_type: str,
    entity_id: int,
    *,
    reason: str,
    details: dict[str, Any],
    priority: int = 0,
) -> int:
    """Upsert one open item; resolved/dismissed history remains untouched."""
    statement = insert(ReviewItem).values(
        type=review_type,
        entity_type=entity_type,
        entity_id=entity_id,
        reason=reason[:1000],
        details=details,
        priority=priority,
        status="open",
    )
    upsert = statement.on_conflict_do_update(
        index_elements=[ReviewItem.type, ReviewItem.entity_type, ReviewItem.entity_id],
        index_where=ReviewItem.status == "open",
        set_={
            "reason": statement.excluded.reason,
            "details": statement.excluded.details,
            "priority": func.greatest(ReviewItem.priority, statement.excluded.priority),
        },
    ).returning(ReviewItem.id)
    return int(db.session.execute(upsert).scalar_one())


def canonical_pair(first: int, second: int) -> tuple[int, int]:
    if first == second:
        raise ValidationFailed("A cluster pair must contain different stories.")
    return min(first, second), max(first, second)


def suggest_cluster(cluster_id: int, candidate_cluster_id: int, score: float) -> int | None:
    """Idempotent grey-zone review; honour canonical and legacy reversed decisions."""
    first, second = canonical_pair(cluster_id, candidate_cluster_id)
    distinct = db.session.execute(
        db.select(ClusterDecision.cluster_a_id).where(
            ClusterDecision.decision == "distinct",
            or_(
                (ClusterDecision.cluster_a_id == first) & (ClusterDecision.cluster_b_id == second),
                (ClusterDecision.cluster_a_id == second) & (ClusterDecision.cluster_b_id == first),
            ),
        )
    ).first()
    if distinct is not None:
        return None
    return raise_item(
        "cluster_suggestion",
        "story_cluster",
        cluster_id,
        reason="Possible related coverage below the automatic join threshold.",
        details={
            "cluster_a_id": first,
            "cluster_b_id": second,
            "candidate_cluster_id": candidate_cluster_id,
            "score": score,
        },
    )
