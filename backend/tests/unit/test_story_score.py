"""Injected-time decay and stable pair normalization without a database."""

from datetime import UTC, datetime, timedelta

import pytest
from flask import Flask

from app.errors import ValidationFailed
from app.services.reviews import canonical_pair
from app.services.stories import decayed_score


@pytest.mark.parametrize("age,count", [(-6, 3), (0, 3), (6, 3), (12, 3), (6, 0)])
def test_score_decay_with_frozen_time(app: Flask, age: int, count: int) -> None:
    now = datetime(2026, 11, 5, 12, tzinfo=UTC)
    with app.app_context():
        assert decayed_score(count, now - timedelta(hours=age), now) == pytest.approx(
            count**0.8 * 2 ** (-max(0, age) / 6)
        )


def test_canonical_pair_and_invalid_timestamps(app: Flask) -> None:
    assert canonical_pair(9, 2) == (2, 9)
    with pytest.raises(ValidationFailed):
        canonical_pair(2, 2)
    with app.app_context(), pytest.raises(ValidationFailed):
        decayed_score(1, datetime(2026, 11, 5), datetime.now(UTC))
