"""Unit tests for pipeline backoff calculations."""

from __future__ import annotations

from app.ingestion.pipeline import compute_backoff_delay


def test_compute_backoff_delay() -> None:
    interval = 600  # 10 minutes

    # 0 failures: interval * 1 = 600s
    assert compute_backoff_delay(interval, 0) == 600
    # 1 failure: interval * 2 = 1200s
    assert compute_backoff_delay(interval, 1) == 1200
    # 2 failures: interval * 4 = 2400s
    assert compute_backoff_delay(interval, 2) == 2400
    # 3 failures: interval * 8 = 4800s
    assert compute_backoff_delay(interval, 3) == 4800
    # 4 failures: interval * 16 = 9600s
    assert compute_backoff_delay(interval, 4) == 9600
    # 5 failures: interval * 32 = 19200s
    assert compute_backoff_delay(interval, 5) == 19200
    # 6 failures: 38400s -> capped at 6 hours (21600s)
    assert compute_backoff_delay(interval, 6) == 21600
    # High failures cap
    assert compute_backoff_delay(interval, 25) == 21600
