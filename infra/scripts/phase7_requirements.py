"""Required browser case inventory; missing, skipped and expected failures fail closed."""

from __future__ import annotations

from collections import Counter
from typing import Any

ROUTES = ("home", "category", "tag", "publisher", "story", "search", "handoff")
PUBLIC_CASES = {
    *(
        f"P7-02 P7-03 P7-04 P7-12 {name} server content and safe attribution"
        for name in ROUTES
    ),
    *(f"P7-12 P7-19 {name} axe scan" for name in ROUTES),
    *(f"P7-12 P7-17 {name} remains usable without scripts" for name in ROUTES),
    *(
        f"P7-12 visible true 404 {path}"
        for path in (
            "/categories/absent",
            "/tags/absent",
            "/publishers/absent",
            "/stories/9999999",
            "/out/9999999",
            "/unknown-route",
        )
    ),
    "P7-05 native Unicode and phrase/exclusion search",
    "P7-06 load more preserves rows/order/focus and coverage count",
    "P7-06 retry and expired cursor recovery retain displayed rows",
    "P7-05 escaped search and keyboard publisher selection",
    "P7-12 P7-20 skip link and keyboard density preserve feed",
    *(
        f"P7-16 P7-19 P7-21 responsive Unicode feed {width}px and 200% zoom"
        for width in (360, 768, 1440)
    ),
    "P7-17 P7-18 branded automatic and stopped/manual publisher journey",
    "P7-03 empty and unsupported/expired navigation states stay distinct",
    "P7-13 unchanged real socket-IP quota rejects forwarded-IP bypass",
}
OUTAGE_CASES = {"P7-03 dependency failure is visible and is not a 404"}


def browser_cases(report: dict[str, Any]) -> list[dict[str, Any]]:
    found = []

    def visit(suite: dict[str, Any]) -> None:
        for case in suite.get("specs", []):
            for test in case.get("tests", []):
                found.append({"title": case["title"], **test})
        for child in suite.get("suites", []):
            visit(child)

    for suite in report.get("suites", []):
        visit(suite)
    return found


def browser_failures(report: dict[str, Any], project: str) -> list[str]:
    if project not in {"public", "outage"}:
        return [f"Unknown browser project: {project}"]
    required = PUBLIC_CASES if project == "public" else OUTAGE_CASES
    cases = browser_cases(report)
    counts = Counter(case["title"] for case in cases)
    problems = []
    if set(counts) != required or any(count != 1 for count in counts.values()):
        problems.append(
            f"Required case inventory mismatch: missing={sorted(required - set(counts))}, "
            f"extra={sorted(set(counts) - required)}, duplicate={sorted(k for k, v in counts.items() if v != 1)}"
        )
    if report.get("errors"):
        problems.append("Browser reporter contains global errors")
    for case in cases:
        results = case.get("results", [])
        if (
            case.get("expectedStatus") != "passed"
            or case.get("status") != "expected"
            or len(results) != 1
            or results[0].get("status") != "passed"
            or results[0].get("retry", 0) != 0
        ):
            problems.append(f"Required case did not pass once: {case['title']}")
    return problems
