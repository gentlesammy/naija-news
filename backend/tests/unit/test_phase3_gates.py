"""Exercise CI guard failures in fresh pytest interpreters, without real services."""

import json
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
            "phase3_gates.PHASE6_REQUIREMENTS = {}\n"
            "phase3_gates.REQUIRED_MODULES = frozenset()\n"
            "phase3_gates.REQUIRED_CASES = frozenset()\n"
            "phase3_gates.PHASE4_REQUIREMENTS = {}\n"
            "phase3_gates.PHASE5_REQUIREMENTS = {}\n"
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


@pytest.mark.parametrize("omit_variant", [False, True])
def test_phase4_gate_requires_variants_and_records_evidence(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, omit_variant: bool
) -> None:
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).resolve().parents[2]))
    monkeypatch.setenv("TEST_DATABASE_URL", "postgresql+psycopg://test:test@localhost/test")
    monkeypatch.setenv("TEST_REDIS_URL", "redis://localhost/15")
    pytester.makeconftest(
        'pytest_plugins = ("tests.phase3_gates",)\n'
        "from tests import phase3_gates\n"
        "phase3_gates.PHASE6_REQUIREMENTS = {}\n"
        "phase3_gates.REQUIRED_MODULES = frozenset()\n"
        "phase3_gates.REQUIRED_CASES = frozenset()\n"
        "phase3_gates.PHASE4_REQUIREMENTS = {'protocol': "
        "('test_protocol.py::test_response[head]', 'test_protocol.py::test_response[304]')}\n"
        "phase3_gates.PHASE5_REQUIREMENTS = {}\n"
    )
    variants = "['head']" if omit_variant else "['head', '304']"
    pytester.makepyfile(
        test_protocol=(
            "import pytest\n@pytest.mark.integration\n"
            f"@pytest.mark.parametrize('variant', {variants})\n"
            "def test_response(variant):\n    assert variant in {'head', '304'}\n"
        )
    )
    output = pytester.path / "evidence"
    result = pytester.runpytest_subprocess(
        "--require-integration",
        "--phase3-evidence-dir",
        str(output),
        "-q",
        "-o",
        "markers=integration: synthetic integration gate",
    )
    evidence = json.loads((output / "phase4-acceptance.json").read_text())
    if omit_variant:
        assert result.ret == pytest.ExitCode.USAGE_ERROR
        assert "Missing required Phase 4 gates" in result.stderr.str()
        assert evidence["requirements"]["protocol"]["status"] == "incomplete-or-failed"
    else:
        result.assert_outcomes(passed=2)
        assert evidence["exit_status"] == 0
        assert evidence["selected_integration_cases"] == 2
        assert evidence["requirements"]["protocol"]["status"] == "passed"
        assert len(evidence["requirements"]["protocol"]["cases"]) == 2
        assert all(
            phases == {"setup": "passed", "call": "passed", "teardown": "passed"}
            for phases in evidence["cases"].values()
        )


@pytest.mark.parametrize("omit_variant", [False, True])
@pytest.mark.parametrize("phase", [5, 6])
def test_query_and_retirement_gates_require_variants_and_record_evidence(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, omit_variant: bool, phase: int
) -> None:
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).resolve().parents[2]))
    monkeypatch.setenv("TEST_DATABASE_URL", "postgresql+psycopg://test:test@localhost/test")
    monkeypatch.setenv("TEST_REDIS_URL", "redis://localhost/15")
    pytester.makeconftest(
        'pytest_plugins = ("tests.phase3_gates",)\n'
        "from tests import phase3_gates\n"
        "phase3_gates.PHASE6_REQUIREMENTS = {}\n"
        "phase3_gates.REQUIRED_MODULES = frozenset()\n"
        "phase3_gates.REQUIRED_CASES = frozenset()\n"
        "phase3_gates.PHASE4_REQUIREMENTS = {}\n"
        "phase3_gates.PHASE5_REQUIREMENTS = {}\n"
        f"phase3_gates.PHASE{phase}_REQUIREMENTS = {{'search': "
        "('test_search.py::test_search_contract[matching]', "
        "'test_search.py::test_search_contract[validator]')}\n"
    )
    variants = "['matching']" if omit_variant else "['matching', 'validator']"
    pytester.makepyfile(
        test_search=(
            "import pytest\n@pytest.mark.integration\n"
            f"@pytest.mark.parametrize('variant', {variants})\n"
            "def test_search_contract(variant):\n    assert variant in {'matching', 'validator'}\n"
        )
    )
    output = pytester.path / "evidence"
    result = pytester.runpytest_subprocess(
        "--require-integration",
        "--phase3-evidence-dir",
        str(output),
        "-q",
        "-o",
        "markers=integration: synthetic integration gate",
    )
    evidence = json.loads((output / f"phase{phase}-acceptance.json").read_text())
    if omit_variant:
        assert result.ret == pytest.ExitCode.USAGE_ERROR
        assert f"Missing required Phase {phase} gates" in result.stderr.str()
        assert evidence["requirements"]["search"]["status"] == "incomplete-or-failed"
    else:
        result.assert_outcomes(passed=2)
        assert evidence["exit_status"] == 0
        assert evidence["selected_integration_cases"] == 2
        assert evidence["requirements"]["search"]["status"] == "passed"
        assert len(evidence["requirements"]["search"]["cases"]) == 2
