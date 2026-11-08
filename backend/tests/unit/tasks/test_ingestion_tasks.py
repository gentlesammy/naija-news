"""Unit tests for ingestion Celery tasks."""

from __future__ import annotations

from unittest.mock import patch

from app.ingestion.pipeline import PipelineResult
from app.tasks.ingestion import fetch_feed_task, schedule_due_feeds_task


def test_schedule_due_feeds_task_dispatches_due_feeds() -> None:
    with (
        patch("app.tasks.ingestion.get_due_feed_ids", return_value=[1, 42]) as mock_get_due,
        patch.object(fetch_feed_task, "apply_async") as mock_apply_async,
    ):
        result = schedule_due_feeds_task()

        mock_get_due.assert_called_once()
        assert mock_apply_async.call_count == 2
        mock_apply_async.assert_any_call(args=[1], queue="ingestion")
        mock_apply_async.assert_any_call(args=[42], queue="ingestion")
        assert result == 2


def test_schedule_due_feeds_task_empty() -> None:
    with (
        patch("app.tasks.ingestion.get_due_feed_ids", return_value=[]) as mock_get_due,
        patch.object(fetch_feed_task, "apply_async") as mock_apply_async,
    ):
        result = schedule_due_feeds_task()

        mock_get_due.assert_called_once()
        mock_apply_async.assert_not_called()
        assert result == 0


def test_fetch_feed_task_success() -> None:
    expected_result = PipelineResult(
        status="success",
        items_seen=10,
        items_new=8,
        items_rejected=1,
        items_duplicate=1,
    )
    with patch(
        "app.tasks.ingestion.fetch_feed_with_lock", return_value=expected_result
    ) as mock_fetch:
        output = fetch_feed_task(5)

        mock_fetch.assert_called_once_with(5)
        assert output == {
            "status": "success",
            "items_seen": 10,
            "items_new": 8,
            "items_rejected": 1,
            "items_duplicate": 1,
            "items_failed": 0,
            "error": None,
        }


def test_fetch_feed_task_locked_skipped() -> None:
    expected_result = PipelineResult(
        status="skipped",
        error="Feed 5 is locked by another worker",
    )
    with patch(
        "app.tasks.ingestion.fetch_feed_with_lock", return_value=expected_result
    ) as mock_fetch:
        output = fetch_feed_task(5)

        mock_fetch.assert_called_once_with(5)
        assert output["status"] == "skipped"
        assert output["error"] == "Feed 5 is locked by another worker"
