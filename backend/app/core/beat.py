"""Docker probe for scheduler-loop progress, independent of task execution.

The heartbeat is written after a completed tick, atomically, using monotonic
time. Even an empty schedule wakes within ten seconds. It is deliberately not
derived from the shelve database mtime, which can stay unchanged while idle.
"""

from __future__ import annotations

import math
import sys
import tempfile
import time
from pathlib import Path

from celery.beat import PersistentScheduler

HEARTBEAT_PATH = Path(tempfile.gettempdir()) / "naijanews-beat-heartbeat"
MAX_TICK_INTERVAL = 10.0
MAX_HEARTBEAT_AGE = 90.0


class HealthcheckedScheduler(PersistentScheduler):
    """Keep Celery's persistent scheduling semantics and publish loop progress."""

    _closed = False

    def setup_schedule(self) -> None:
        # Called only for the real scheduler, not Celery's lazy introspection instance.
        HEARTBEAT_PATH.unlink(missing_ok=True)
        super().setup_schedule()

    def tick(self) -> float:
        delay = super().tick()
        pending = HEARTBEAT_PATH.with_suffix(".tmp")
        pending.write_text(str(time.monotonic()), encoding="ascii")
        pending.replace(HEARTBEAT_PATH)
        return min(delay, MAX_TICK_INTERVAL)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            super().close()
        finally:
            HEARTBEAT_PATH.unlink(missing_ok=True)


def heartbeat_is_fresh() -> bool:
    """A missing, corrupt, stale or future marker fails closed."""
    try:
        stamp = float(HEARTBEAT_PATH.read_text(encoding="ascii"))
        age = time.monotonic() - stamp
        return math.isfinite(age) and 0 <= age <= MAX_HEARTBEAT_AGE
    except (OSError, ValueError):
        return False


if __name__ == "__main__":
    sys.exit(0 if heartbeat_is_fresh() else 1)
