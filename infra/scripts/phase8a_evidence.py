"""Required admin browser and real HTTPS evidence inventories."""

from __future__ import annotations

from collections import Counter
from typing import Any

from phase7_requirements import browser_cases

SYNTHETIC_CASES = {
    "production documents propagate distinct nonces, apply privacy headers, "
    "and keep the public shell separate",
    "password and TOTP sign-in use exact Origin, rotate CSRF, and preserve only safe destinations",
    "owner invites, keyboard cancellation, recipient enrolment, and new login",
    "owners paginate, revoke sessions, change roles, deactivate, reactivate and reset",
    *(
        f"{role} cannot open owner controls and direct fixture API calls are denied"
        for role in ("viewer", "editor")
    ),
    "a stale selected target and lost owner permissions stop writes",
    "network uncertainty clears private state, blocks duplicates, and requires an explicit reread",
    "no protected flash while identity is checked, and revoked current sessions return to sign-in",
    "step-up expiry, recovery codes, password validation, and responsive layout",
    "expired password challenge, CSRF rejection and Retry-After require explicit action",
    *(
        f"{mode} shows a one-time setup key and recovery codes"
        for mode in ("enrolment", "recovery")
    ),
    *(f"P8A-17 owner keyboard dialog and axe at {width}px and 200% zoom" for width in (640, 1280)),
}
LIVE_JOURNEYS = {
    "trusted-tls-csp-and-frame-denial",
    "owner-enrolment-and-first-party-cookies",
    "owner-invitation-enrolment-and-sign-in",
    "step-up-expiry-password-change-and-logout",
    "recovery-and-idle-session-expiry",
    "login-lockout-at-real-threshold",
}
LIVE_GROUPS = {
    "https-network-cors-and-csrf",
    "real-chromium",
    "lost-enqueue-worker-and-provider-recovery",
    "redis-and-postgres-fail-closed",
    "cross-process-consumption-and-revocation",
}


def _inventory(counts: Counter[str], required: set[str], lane: str) -> list[str]:
    missing = sorted(required - set(counts))
    extra = sorted(set(counts) - required)
    duplicate = sorted(name for name, count in counts.items() if count != 1)
    if not (missing or extra or duplicate):
        return []
    return [f"{lane} inventory differs: missing={missing}, extra={extra}, duplicate={duplicate}"]


def synthetic_failures(report: dict[str, Any]) -> list[str]:
    cases = browser_cases(report)
    failures = _inventory(
        Counter(case["title"] for case in cases), SYNTHETIC_CASES, "Admin browser"
    )
    if report.get("errors"):
        failures.append("Admin browser reporter contains global errors")
    for case in cases:
        results = case.get("results", [])
        if (
            case.get("expectedStatus") != "passed"
            or case.get("status") != "expected"
            or len(results) != 1
            or results[0].get("status") != "passed"
            or results[0].get("retry") != 0
        ):
            failures.append(f"Admin browser case did not pass once: {case['title']}")
    return failures


def live_failures(report: dict[str, Any]) -> list[str]:
    groups = report.get("cases", {})
    failures = _inventory(Counter(groups.keys()), LIVE_GROUPS, "Admin HTTPS")
    journeys = report.get("browser_cases", [])
    failures.extend(_inventory(Counter(journeys), LIVE_JOURNEYS, "Real Chromium"))
    if report.get("failed"):
        failures.append("HTTPS runner recorded an execution failure")
    if report.get("cleanup") != {"containers": 0, "networks": 0}:
        failures.append("HTTPS cleanup evidence is incomplete")
    if groups.get("real-chromium", {}).get("count") != len(LIVE_JOURNEYS):
        failures.append("HTTPS browser group count differs")
    for name, group in groups.items():
        if group.get("status") != "passed":
            failures.append(f"HTTPS group did not pass: {name}")
    return failures
