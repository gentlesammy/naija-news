"""Regression checks for acceptance evidence that could otherwise look green."""

import copy
import unittest

from phase7_requirements import OUTAGE_CASES, browser_failures


class EvidenceGateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.report = {
            "suites": [
                {
                    "specs": [
                        {
                            "title": next(iter(OUTAGE_CASES)),
                            "tests": [
                                {
                                    "expectedStatus": "passed",
                                    "status": "expected",
                                    "results": [{"status": "passed", "retry": 0}],
                                }
                            ],
                        }
                    ]
                }
            ],
            "errors": [],
        }

    def test_complete_once_passing_evidence_is_accepted(self) -> None:
        self.assertEqual(browser_failures(self.report, "outage"), [])

    def test_missing_required_case_cannot_pass(self) -> None:
        self.report["suites"] = []
        self.assertTrue(browser_failures(self.report, "outage"))

    def test_unknown_project_cannot_reuse_another_inventory(self) -> None:
        self.assertTrue(browser_failures(self.report, "typo"))

    def test_skipped_expected_failure_flaky_or_retried_case_cannot_pass(self) -> None:
        for field, value in (("expectedStatus", "failed"), ("status", "skipped")):
            report = copy.deepcopy(self.report)
            report["suites"][0]["specs"][0]["tests"][0][field] = value
            self.assertTrue(browser_failures(report, "outage"))
        for field, value in (("status", "skipped"), ("retry", 1)):
            report = copy.deepcopy(self.report)
            report["suites"][0]["specs"][0]["tests"][0]["results"][0][field] = value
            self.assertTrue(browser_failures(report, "outage"))

    def test_duplicate_or_global_error_cannot_pass(self) -> None:
        self.report["errors"] = ["setup failed"]
        self.assertTrue(browser_failures(self.report, "outage"))
        self.report["errors"] = []
        self.report["suites"].append(copy.deepcopy(self.report["suites"][0]))
        self.assertTrue(browser_failures(self.report, "outage"))


if __name__ == "__main__":
    unittest.main()
