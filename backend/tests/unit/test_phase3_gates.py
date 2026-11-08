"""Exercise CI guard failures in fresh pytest interpreters, without real services."""

from pathlib import Path

import pytest

pytest_plugins = ("pytester",)


@pytest.mark.parametrize(
    "mode",
    ["missing-urls", "empty-selection", "missing-gates", "skip", "setup-skip", "xfail", "pass"],
)
def test_required_gate_rejects_false_success(
    pytester: pytest.Pytester,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
) -> None:
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).resolve().parents[2]))
    monkeypatch.setenv("TEST_DATABASE_URL", "postgresql+psycopg://test:test@localhost/test")
    monkeypatch.setenv("TEST_REDIS_URL", "redis://localhost/15")
    if mode == "missing-urls":
        monkeypatch.delenv("TEST_REDIS_URL")
    setup = 'pytest_plugins = ("tests.phase3_gates",)\n'
    if mode != "missing-gates":
        # Isolate the reporting guard from module-presence checks in these synthetic cases.
        setup += (
            "from tests import phase3_gates\n"
            "phase3_gates.REQUIRED_MODULES = frozenset()\n"
            "phase3_gates.REQUIRED_CASES = frozenset()\n"
        )
    pytester.makeconftest(setup)
    marker = "" if mode == "empty-selection" else "@pytest.mark.integration\n"
    code = "pytest.skip('intentional skip')" if mode == "skip" else "assert True"
    if mode == "xfail":
        marker += "@pytest.mark.xfail(reason='intentional xfail')\n"
        code = "assert False"
    elif mode == "setup-skip":
        marker += "@pytest.mark.skip(reason='intentional setup skip')\n"
    pytester.makepyfile("import pytest\n" + marker + "def test_gate():\n    " + code + "\n")
    result = pytester.runpytest_subprocess(
        "--require-integration",
        "--strict-markers",
        "-q",
        "-o",
        "markers=integration: synthetic integration gate",
    )
    if mode in {"missing-urls", "empty-selection", "missing-gates"}:
        assert result.ret == pytest.ExitCode.USAGE_ERROR
        expected = {
            "missing-urls": "TEST_REDIS_URL",
            "empty-selection": "No integration tests selected",
            "missing-gates": "Missing required Phase 3 gates",
        }[mode]
        assert expected in result.stderr.str() + result.stdout.str()
    elif mode in {"skip", "setup-skip", "xfail"}:
        assert result.ret == pytest.ExitCode.TESTS_FAILED
        outcomes = result.parseoutcomes()
        assert outcomes.get("failed", 0) + outcomes.get("errors", 0) == 1
        assert outcomes.get("skipped", 0) == outcomes.get("xfailed", 0) == 0
    else:
        result.assert_outcomes(passed=1)
