"""Opt-in acceptance gate: missing services, missing cases, and skips cannot pass CI."""

import json
import os
import time
from collections.abc import Generator
from pathlib import Path

import pytest
from pluggy import Result

from tests.phase4_requirements import PHASE4_REQUIREMENTS
from tests.phase5_requirements import PHASE5_REQUIREMENTS
from tests.phase6_requirements import PHASE6_REQUIREMENTS

REQUIRED_MODULES = frozenset(
    {
        "test_atomic_assignment.py",
        "test_cache_transactions.py",
        "test_classification.py",
        "test_clustering_quality.py",
        "test_content_dedup_race.py",
        "test_public_projections.py",
        "test_public_endpoints.py",
        "test_public_arrivals.py",
        "test_stories_and_updates.py",
        "test_public_response_cache.py",
        "test_public_rate_limits.py",
        "test_search_http.py",
        "test_search_navigation.py",
        "test_publisher_search.py",
        "test_publisher_search_http.py",
        "test_query_response_cache.py",
        "test_public_acceptance.py",
        "test_public_openapi.py",
        "test_metadata_versions.py",
        "test_revalidation.py",
        "test_revalidation_process.py",
        "test_stage38_pipeline.py",
        "test_stage38_retention.py",
        "test_phase31_migration.py",
    }
)
REQUIRED_CASES = frozenset(
    {
        "test_clustering_quality[development]",
        "test_clustering_quality[holdout]",
        "test_two_independent_connections_serialize_assignment[False]",
        "test_two_independent_connections_serialize_assignment[True]",
        "test_thirty_commits_dispatch_to_independent_workers",
        "test_concurrent_feeds_recheck_content_after_assignment_lock",
        "test_read_queries_are_constant_and_do_not_autoflush",
        "test_500_article_traversal_excludes_concurrent_and_backdated_arrivals",
        "test_independent_writers_cannot_publish_out_of_commit_order",
        "test_arrival_migration_backfills_only_eligible_rows_and_round_trips",
        "test_reference_snapshot_survives_renames_and_skips_inactive_rows",
        "test_metadata_savepoints_and_orm_dml",
        "test_five_outlets_outrank_singleton_with_live_distinct_counts",
        "test_rank_snapshot_freezes_order_and_scores_while_hiding_members",
        "test_coverage_pages_locked_lead_fallback_and_story_cursor_binding",
        "test_polling_is_one_read_only_sql_statement",
        "test_polling_count_uses_arrivals_and_surviving_visibility",
        "test_committed_save_changes_next_article_read_and_rollback_does_not",
        "test_commit_during_http_cache_fill_uses_new_generation",
        "test_lost_invalidation_and_repeated_304_cannot_extend_old_data",
        "test_story_freshness_is_capped_at_epoch_boundary",
        "test_active_writer_session_cannot_publish_uncommitted_projection",
        "test_cached_article_cursor_rechecks_database_generation",
        "test_quota_is_shared_across_apps_endpoints_and_methods",
        "test_concurrent_workers_cannot_each_spend_a_full_quota",
        "test_actual_default_is_120_and_invalid_news_paths_count",
        "test_limiter_outages_fail_closed_and_recover",
        "test_cached_and_conditional_reads_still_consume_quota",
        "test_invalid_paths_cannot_bypass_rate_limits",
    }
)


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("phase3")
    group.addoption(
        "--require-integration",
        action="store_true",
        help="Require all Phase 3, Phase 4, Phase 5 and Phase 6 gates, without skips/xfails.",
    )
    group.addoption(
        "--phase3-evidence-dir",
        type=Path,
        help="Write acceptance, quality, and cross-process JSON evidence here.",
    )


def pytest_configure(config: pytest.Config) -> None:
    if config.getoption("--require-integration"):
        if not all(os.environ.get(key) for key in ("TEST_DATABASE_URL", "TEST_REDIS_URL")):
            raise pytest.UsageError(
                "--require-integration needs TEST_DATABASE_URL and TEST_REDIS_URL "
                "pointing to disposable services"
            )
        config.pluginmanager.register(Phase3Gates(config), "phase3-required-gates")


class Phase3Gates:
    def __init__(self, config: pytest.Config) -> None:
        self.config = config
        self.started = time.perf_counter()
        self.selected: dict[str, str] = {}
        self.reports: dict[str, dict[str, str]] = {}

    def pytest_collection_finish(self, session: pytest.Session) -> None:
        selected = [item for item in session.items if "integration" in item.keywords]
        if not selected:
            raise pytest.UsageError("No integration tests selected for required Phase 3 gates")
        modules = {item.path.name for item in selected}
        cases = {item.name for item in selected}
        missing = sorted(REQUIRED_MODULES - modules)
        missing.extend(
            sorted(
                case
                for case in REQUIRED_CASES
                if not any(name == case or name.startswith(case + "[") for name in cases)
            )
        )
        if missing:
            raise pytest.UsageError("Missing required Phase 3 gates: " + ", ".join(missing))
        self.selected = {item.nodeid: f"{item.path.name}::{item.name}" for item in selected}
        required = {case for cases in PHASE4_REQUIREMENTS.values() for case in cases}
        missing_phase4 = sorted(case for case in required if not self._matching(case))
        if missing_phase4:
            raise pytest.UsageError("Missing required Phase 4 gates: " + ", ".join(missing_phase4))
        required_phase5 = {case for cases in PHASE5_REQUIREMENTS.values() for case in cases}
        missing_phase5 = sorted(case for case in required_phase5 if not self._matching(case))
        if missing_phase5:
            raise pytest.UsageError("Missing required Phase 5 gates: " + ", ".join(missing_phase5))
        required_phase6 = {case for cases in PHASE6_REQUIREMENTS.values() for case in cases}
        missing_phase6 = sorted(case for case in required_phase6 if not self._matching(case))
        if missing_phase6:
            raise pytest.UsageError("Missing required Phase 6 gates: " + ", ".join(missing_phase6))

    def _matching(self, case: str) -> list[str]:
        return [
            node
            for node, name in self.selected.items()
            if name == case or name.startswith(case + "[")
        ]

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_makereport(
        self,
        item: pytest.Item,
        call: pytest.CallInfo[None],
    ) -> Generator[None, Result[pytest.TestReport], None]:
        outcome = yield
        report = outcome.get_result()
        if "integration" in item.keywords and (report.skipped or hasattr(report, "wasxfail")):
            report.outcome = "failed"
            report.longrepr = f"Required integration gate skipped or xfailed: {item.nodeid}"
            if hasattr(report, "wasxfail"):
                del report.wasxfail
        if "integration" in item.keywords:
            self.reports.setdefault(item.nodeid, {})[report.when] = report.outcome

    def pytest_sessionfinish(self, session: pytest.Session, exitstatus: int) -> None:
        output = self.config.getoption("--phase3-evidence-dir")
        if output is None:
            return
        requirements = {}
        for name, cases in PHASE4_REQUIREMENTS.items():
            nodes = sorted({node for case in cases for node in self._matching(case)})
            passed = (
                all(self._matching(case) for case in cases)
                and bool(nodes)
                and all(
                    self.reports.get(node)
                    == {"setup": "passed", "call": "passed", "teardown": "passed"}
                    for node in nodes
                )
            )
            requirements[name] = {
                "status": "passed" if passed else "incomplete-or-failed",
                "cases": nodes,
            }
        phase5_requirements = {}
        for name, cases in PHASE5_REQUIREMENTS.items():
            nodes = sorted({node for case in cases for node in self._matching(case)})
            passed = (
                all(self._matching(case) for case in cases)
                and bool(nodes)
                and all(
                    self.reports.get(node)
                    == {"setup": "passed", "call": "passed", "teardown": "passed"}
                    for node in nodes
                )
            )
            phase5_requirements[name] = {
                "status": "passed" if passed else "incomplete-or-failed",
                "cases": nodes,
            }
        output.mkdir(parents=True, exist_ok=True)
        phase6_requirements = {}
        for name, cases in PHASE6_REQUIREMENTS.items():
            nodes = sorted({node for case in cases for node in self._matching(case)})
            passed = (
                all(self._matching(case) for case in cases)
                and bool(nodes)
                and all(
                    self.reports.get(node)
                    == {"setup": "passed", "call": "passed", "teardown": "passed"}
                    for node in nodes
                )
            )
            phase6_requirements[name] = {
                "status": "passed" if passed else "incomplete-or-failed",
                "cases": nodes,
            }
        (output / "phase6-acceptance.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "exit_status": int(exitstatus),
                    "duration_seconds": time.perf_counter() - self.started,
                    "selected_integration_cases": len(self.selected),
                    "requirements": phase6_requirements,
                    "cases": self.reports,
                },
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        (output / "phase4-acceptance.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "exit_status": int(exitstatus),
                    "duration_seconds": time.perf_counter() - self.started,
                    "selected_integration_cases": len(self.selected),
                    "requirements": requirements,
                    "cases": self.reports,
                },
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        (output / "phase5-acceptance.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "exit_status": int(exitstatus),
                    "duration_seconds": time.perf_counter() - self.started,
                    "selected_integration_cases": len(self.selected),
                    "requirements": phase5_requirements,
                    "cases": self.reports,
                },
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
