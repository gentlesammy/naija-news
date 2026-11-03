"""Unit tests for feed scheduler logic."""

from __future__ import annotations

from unittest.mock import patch

from flask import Flask

from app.ingestion.pipeline import PipelineResult
from app.ingestion.scheduler import FEED_LOCK_TIMEOUT_SECONDS, fetch_feed_with_lock


def test_fetch_feed_with_lock_executes_when_lock_acquired(app: Flask) -> None:
    expected_result = PipelineResult(status="success", items_seen=3, items_new=3)

    with (
        app.app_context(),
        patch("app.ingestion.scheduler.redis_lock") as mock_lock_ctx,
        patch("app.ingestion.scheduler.run_pipeline", return_value=expected_result) as mock_run,
    ):
        mock_lock_ctx.return_value.__enter__.return_value = True

        result = fetch_feed_with_lock(12)

        mock_lock_ctx.assert_called_once()
        args, kwargs = mock_lock_ctx.call_args
        assert args[1] == "feed_lock:12"
        assert kwargs["timeout"] == FEED_LOCK_TIMEOUT_SECONDS

        mock_run.assert_called_once_with(12)
        assert result == expected_result


def test_fetch_feed_with_lock_skips_when_lock_not_acquired(app: Flask) -> None:
    with (
        app.app_context(),
        patch("app.ingestion.scheduler.redis_lock") as mock_lock_ctx,
        patch("app.ingestion.scheduler.run_pipeline") as mock_run,
    ):
        mock_lock_ctx.return_value.__enter__.return_value = False

        result = fetch_feed_with_lock(12)

        mock_run.assert_not_called()
        assert result.status == "skipped"
        assert "locked by another worker" in (result.error or "")
