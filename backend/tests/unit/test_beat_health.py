"""A quiet schedule is healthy; a stale scheduler heartbeat is not."""

from pathlib import Path

import pytest
from flask import Flask

from app.core import beat


@pytest.fixture
def scheduler(app: Flask, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(beat, "HEARTBEAT_PATH", tmp_path / "heartbeat")
    instance = beat.HealthcheckedScheduler(
        app=app.extensions["celery"],
        schedule_filename=str(tmp_path / "schedule"),
        max_interval=300,
    )
    yield instance
    instance.close()


@pytest.mark.parametrize("schedule", [{}, {"future": {"task": "health.ping", "schedule": 3600}}])
def test_idle_and_future_schedules_refresh_heartbeat(scheduler, schedule: dict) -> None:
    scheduler.schedule.clear()
    scheduler.update_from_dict(schedule)
    delay = scheduler.tick()
    assert 0 < delay <= beat.MAX_TICK_INTERVAL
    assert beat.heartbeat_is_fresh()


@pytest.mark.parametrize("value", [None, "", "garbage", "nan", "inf", "0", "1000"])
def test_missing_invalid_stale_or_future_heartbeat(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    value: str | None,
) -> None:
    path = tmp_path / "heartbeat"
    monkeypatch.setattr(beat, "HEARTBEAT_PATH", path)
    monkeypatch.setattr(beat.time, "monotonic", lambda: 200.0)
    if value is not None:
        path.write_text(value)
    assert not beat.heartbeat_is_fresh()


def test_stall_is_detected_without_redis_probe(scheduler, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(beat.time, "monotonic", lambda: 200.0)
    scheduler.tick()
    monkeypatch.setattr(beat.time, "monotonic", lambda: 200 + beat.MAX_HEARTBEAT_AGE + 1)
    assert not beat.heartbeat_is_fresh()


def test_closing_scheduler_removes_heartbeat(scheduler) -> None:
    scheduler.tick()
    scheduler.close()
    assert not beat.heartbeat_is_fresh()


def test_failed_tick_does_not_refresh_heartbeat(scheduler, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken_tick(self) -> float:
        raise RuntimeError("scheduler failed")

    monkeypatch.setattr(beat.PersistentScheduler, "tick", broken_tick)
    with pytest.raises(RuntimeError, match="scheduler failed"):
        scheduler.tick()
    assert not beat.heartbeat_is_fresh()


def test_lazy_introspection_preserves_live_heartbeat(scheduler, app: Flask) -> None:
    scheduler.tick()
    previous = beat.HEARTBEAT_PATH.read_text()
    beat.HealthcheckedScheduler(app=app.extensions["celery"], lazy=True)
    assert beat.HEARTBEAT_PATH.read_text() == previous


def test_startup_discards_previous_marker(app: Flask, tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "heartbeat"
    path.write_text(str(beat.time.monotonic()))
    monkeypatch.setattr(beat, "HEARTBEAT_PATH", path)
    instance = beat.HealthcheckedScheduler(
        app=app.extensions["celery"],
        schedule_filename=str(tmp_path / "schedule"),
    )
    try:
        assert not beat.heartbeat_is_fresh()
        instance.tick()
        assert beat.heartbeat_is_fresh()
    finally:
        instance.close()
