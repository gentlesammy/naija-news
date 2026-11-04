"""Unit tests for custom CLI commands."""

from __future__ import annotations

from unittest.mock import patch

from flask import Flask

from app.ingestion.pipeline import PipelineResult
from app.ingestion.retention import RetentionResult


def test_cli_feeds_fetch_success(app: Flask) -> None:
    expected_result = PipelineResult(
        status="success",
        items_seen=12,
        items_new=8,
        items_duplicate=2,
        items_rejected=2,
    )
    runner = app.test_cli_runner()

    with patch("app.cli.run_pipeline", return_value=expected_result) as mock_run:
        result = runner.invoke(args=["feeds", "fetch", "42"])

        assert result.exit_code == 0
        mock_run.assert_called_once_with(42)
        assert "Fetching feed 42..." in result.output
        assert "Status: success" in result.output
        assert "items seen: 12" in result.output
        assert "items new: 8" in result.output
        assert "items duplicate: 2" in result.output
        assert "items rejected: 2" in result.output


def test_cli_feeds_fetch_failure(app: Flask) -> None:
    expected_result = PipelineResult(
        status="failed",
        items_seen=0,
        items_new=0,
        items_duplicate=0,
        items_rejected=0,
        error="HTTP 500 Internal Server Error",
    )
    runner = app.test_cli_runner()

    with patch("app.cli.run_pipeline", return_value=expected_result) as mock_run:
        result = runner.invoke(args=["feeds", "fetch", "99"])

        assert result.exit_code == 0
        mock_run.assert_called_once_with(99)
        assert "Status: failed" in result.output
        assert "error: HTTP 500 Internal Server Error" in result.output


def test_cli_retention_run_dry_run(app: Flask) -> None:
    expected_result = RetentionResult(
        articles_pruned=100,
        clusters_pruned=50,
        images_pruned=40,
        fetch_runs_pruned=300,
        rejected_items_pruned=80,
        dry_run=True,
    )
    runner = app.test_cli_runner()

    with patch("app.cli.prune_expired_data", return_value=expected_result) as mock_prune:
        result = runner.invoke(args=["retention", "run", "--dry-run"])

        assert result.exit_code == 0
        mock_prune.assert_called_once_with(dry_run=True)
        assert "(dry run)" in result.output
        assert "articles pruned: 100" in result.output
        assert "orphaned clusters pruned: 50" in result.output
        assert "Dry run complete. No rows were deleted." in result.output


def test_cli_retention_run_committed(app: Flask) -> None:
    expected_result = RetentionResult(
        articles_pruned=25,
        clusters_pruned=10,
        images_pruned=5,
        fetch_runs_pruned=60,
        rejected_items_pruned=15,
        dry_run=False,
    )
    runner = app.test_cli_runner()

    with patch("app.cli.prune_expired_data", return_value=expected_result) as mock_prune:
        result = runner.invoke(args=["retention", "run"])

        assert result.exit_code == 0
        mock_prune.assert_called_once_with(dry_run=False)
        assert "articles pruned: 25" in result.output
        assert "Retention pruning complete." in result.output


def test_cli_feeds_status(app: Flask) -> None:
    from app.services.publishers import FeedFailureInfo, FeedStatusSummary

    mock_summary = FeedStatusSummary(
        total_feeds=10,
        active_feeds=8,
        approved_feeds=9,
        total_runs_24h=100,
        success_rate_24h=95.0,
        failing_feeds=[
            FeedFailureInfo(
                feed_id=5,
                publisher_name="Sample",
                is_active=False,
                consecutive_failures=20,
                last_error="HTTP 403 Forbidden",
            )
        ],
    )
    runner = app.test_cli_runner()
    with patch("app.services.publishers.get_feed_status_summary", return_value=mock_summary):
        result = runner.invoke(args=["feeds", "status"])
        assert result.exit_code == 0
        assert "=== Feed Status Overview ===" in result.output
        assert "Total Feeds:    10" in result.output
        assert "Active Feeds:   8" in result.output
        assert "Success Rate: 95.0%" in result.output
        assert "Feed #5 [DISABLED] (Sample): 20 failures" in result.output
