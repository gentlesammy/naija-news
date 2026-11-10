"""Time-dependent ranking changes only at its documented UTC epoch boundary."""

from datetime import UTC, datetime, timedelta, timezone

from app.services.public_stories import _reference_time


def test_rank_epoch_boundary_and_timezone_equivalence():
    before = datetime(2026, 11, 10, 12, 0, 9, 999999, tzinfo=UTC)
    boundary = datetime(2026, 11, 10, 12, 0, 10, tzinfo=UTC)
    assert _reference_time(before) == datetime(2026, 11, 10, 12, 0, 5, tzinfo=UTC)
    assert _reference_time(boundary) == boundary
    assert _reference_time(before.astimezone(timezone(timedelta(hours=1)))) == _reference_time(
        before
    )
