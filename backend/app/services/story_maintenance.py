"""Bounded, restartable reconciliation of legacy automatic story leads."""

from dataclasses import dataclass
from datetime import UTC, datetime

from app.core.cache import invalidate_after_commit
from app.errors import Conflict, ValidationFailed
from app.extensions import db
from app.models.stories import StoryCluster
from app.services.cache_scopes import cluster_scopes
from app.services.stories import acquire_assignment_lock, recompute_cluster


@dataclass(frozen=True)
class LeadReconciliation:
    examined: int
    changed: int
    next_after_id: int | None


def reconcile_leads(*, after_id: int = 0, limit: int = 100) -> LeadReconciliation:
    """One owning transaction, at most 100 stories; no arrivals or external I/O."""
    if after_id < 0 or not 1 <= limit <= 100:
        raise ValidationFailed("Use a nonnegative after_id and a limit from 1 to 100.")
    if db.session().in_transaction():
        raise Conflict("Lead reconciliation requires a clean owning session.")
    try:
        acquire_assignment_lock()
        ids = list(
            db.session.execute(
                db.select(StoryCluster.id)
                .where(StoryCluster.id > after_id)
                .order_by(StoryCluster.id)
                .limit(limit + 1)
            ).scalars()
        )
        changed = 0
        for cluster_id in ids[:limit]:
            cluster = db.session.get(StoryCluster, cluster_id)
            if cluster is None:
                raise Conflict("Story disappeared during lead reconciliation.")
            before = (
                cluster.lead_article_id,
                cluster.primary_category_id,
                cluster.article_count,
                cluster.publisher_count,
                cluster.first_seen_at,
                cluster.last_updated_at,
            )
            scopes = cluster_scopes(cluster_id)
            recompute_cluster(cluster_id, reference_time=datetime.now(UTC))
            after = (
                cluster.lead_article_id,
                cluster.primary_category_id,
                cluster.article_count,
                cluster.publisher_count,
                cluster.first_seen_at,
                cluster.last_updated_at,
            )
            if before != after:
                invalidate_after_commit(scopes)
                changed += 1
        db.session.commit()
        return LeadReconciliation(
            min(len(ids), limit), changed, ids[limit - 1] if len(ids) > limit else None
        )
    except Exception:
        db.session.rollback()
        raise
