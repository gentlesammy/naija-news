"""The admin evidence gate rejects omissions, retries and incomplete cleanup."""

from __future__ import annotations

from unittest import TestCase

from phase8a_evidence import (
    LIVE_GROUPS,
    LIVE_JOURNEYS,
    SYNTHETIC_CASES,
    live_failures,
    synthetic_failures,
)


def browser_report():
    return {
        "suites": [
            {
                "specs": [
                    {
                        "title": title,
                        "tests": [
                            {
                                "expectedStatus": "passed",
                                "status": "expected",
                                "results": [{"status": "passed", "retry": 0}],
                            }
                        ],
                    }
                    for title in sorted(SYNTHETIC_CASES)
                ]
            }
        ]
    }


def https_report():
    return {
        "cases": {
            name: {
                "status": "passed",
                **({"count": len(LIVE_JOURNEYS)} if name == "real-chromium" else {}),
            }
            for name in LIVE_GROUPS
        },
        "browser_cases": sorted(LIVE_JOURNEYS),
        "cleanup": {"containers": 0, "networks": 0},
    }


class EvidenceTests(TestCase):
    def test_complete_reports_pass(self):
        self.assertEqual(synthetic_failures(browser_report()), [])
        self.assertEqual(live_failures(https_report()), [])

    def test_required_parameter_cannot_be_replaced_or_duplicated(self):
        report = browser_report()
        cases = report["suites"][0]["specs"]
        cases[-1] = cases[0]
        self.assertTrue(synthetic_failures(report))
        report = https_report()
        report["browser_cases"][-1] = report["browser_cases"][0]
        self.assertTrue(live_failures(report))

    def test_skip_expected_failure_and_retry_fail(self):
        for edit in (
            {"expectedStatus": "failed"},
            {"status": "skipped"},
            {"results": [{"status": "failed", "retry": 0}]},
            {"results": [{"status": "passed", "retry": 1}]},
            {"results": [{"status": "passed"}]},
        ):
            with self.subTest(edit=edit):
                report = browser_report()
                report["suites"][0]["specs"][0]["tests"][0].update(edit)
                self.assertTrue(synthetic_failures(report))

    def test_incomplete_cleanup_or_failed_group_fails(self):
        for edit in (
            {"cleanup": {"containers": 1, "networks": 0}},
            {"failed": {"case": "startup"}},
        ):
            with self.subTest(edit=edit):
                report = https_report()
                report.update(edit)
                self.assertTrue(live_failures(report))
        report = https_report()
        report["cases"]["real-chromium"]["status"] = "skipped"
        self.assertTrue(live_failures(report))
