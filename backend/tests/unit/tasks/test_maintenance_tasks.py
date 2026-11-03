"""Unit tests for maintenance Celery tasks."""

from __future__ import annotations

from unittest.mock import patch

from app.ingestion.retention import RetentionResult
from app.tasks.maintenance import prune_expired_data_task


def test_prune_expired_data_task() -> None:
    expected_result = RetentionResult(
        articles_pruned=15,
        clusters_pruned=10,
        images_pruned=8,
        fetch_runs_pruned=40,
        rejected_items_pruned=25,
        dry_run=False,
    )
    with patch(
        "app.tasks.maintenance.prune_expired_data", return_value=expected_result
    ) as mock_prune:
        result = prune_expired_data_task(dry_run=False)

        mock_prune.assert_called_once_with(dry_run=False)
        assert result == {
            "articles_pruned": 15,
            "clusters_pruned": 10,
            "images_pruned": 8,
            "fetch_runs_pruned": 40,
            "rejected_items_pruned": 25,
            "dry_run": False,
        }


def test_prune_expired_data_task_dry_run() -> None:
    expected_result = RetentionResult(
        articles_pruned=5,
        clusters_pruned=2,
        images_pruned=1,
        fetch_runs_pruned=10,
        rejected_items_pruned=3,
        dry_run=True,
    )
    with patch(
        "app.tasks.maintenance.prune_expired_data", return_value=expected_result
    ) as mock_prune:
        result = prune_expired_data_task(dry_run=True)

        mock_prune.assert_called_once_with(dry_run=True)
        assert result["dry_run"] is True
        assert result["articles_pruned"] == 5
