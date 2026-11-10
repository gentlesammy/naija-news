"""Shared capture and ordered-ID SQL for public reference/ranking snapshots."""

import hashlib
import json
from datetime import datetime
from typing import Any
from typing import cast as typing_cast

from redis.exceptions import RedisError
from sqlalchemy import BigInteger, cast, func
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.sql.selectable import TableValuedAlias

from app.core.cache import read_versions
from app.core.snapshots import (
    MAX_SNAPSHOT_BYTES,
    MAX_SNAPSHOT_ITEMS,
    Snapshot,
    SnapshotUnavailable,
    find_snapshot,
    store_snapshot,
)
from app.extensions import db


def capture_snapshot(binding: str, scopes: list[str], query: Any, *, now: datetime) -> Snapshot:
    """Scalar row shapes are chosen by domain services, never request expressions."""
    try:
        for _ in range(2):
            before = read_versions(scopes).identity
            reuse = hashlib.sha256(
                json.dumps([binding, before, int(now.timestamp()) // 5]).encode()
            ).hexdigest()
            snapshot = find_snapshot(reuse, binding)
            if snapshot is not None:
                if read_versions(scopes).identity == before:
                    return snapshot
                continue
            positions: list[tuple[str | int, ...]] = []
            encoded_size = 256
            result = db.session.execute(
                query.limit(MAX_SNAPSHOT_ITEMS + 1).execution_options(yield_per=500)
            )
            try:
                for row in result:
                    position = typing_cast(tuple[str | int, ...], tuple(row))
                    encoded_size += len(json.dumps(position, separators=(",", ":")).encode()) + 1
                    if len(positions) >= MAX_SNAPSHOT_ITEMS or encoded_size > MAX_SNAPSHOT_BYTES:
                        raise SnapshotUnavailable("Public snapshot exceeds its capacity.")
                    positions.append(position)
            finally:
                result.close()
            if read_versions(scopes).identity == before:
                return store_snapshot(reuse, binding, positions, now=now)
    except RedisError as exc:
        raise SnapshotUnavailable("Public paging requires the snapshot store.") from exc
    raise SnapshotUnavailable("Data changed during capture; retry shortly.")


def snapshot_id_rows(snapshot: Snapshot, start: int) -> TableValuedAlias:
    """Bound an array so SQL can fill a page after live eligibility exclusions."""
    return (
        func.unnest(cast([p[-1] for p in snapshot.positions[start:]], ARRAY(BigInteger)))
        .table_valued("id", with_ordinality="ordinal")
        .render_derived()
        .alias("snapshot_ids")
    )
