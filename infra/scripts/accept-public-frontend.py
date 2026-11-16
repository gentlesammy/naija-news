"""Full Stage 7 browser/axe/mobile acceptance on the owned disposable stack.

Inherits Stage 7.9's normal commit proof and cleanup; never rewrites its evidence.
Run backend/quality checks sequentially before this memory-intensive browser stack.
"""

from __future__ import annotations

import argparse
import gzip
import http.client
import json
import subprocess
import time
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from phase7_requirements import browser_cases, browser_failures

SCRIPT = Path(__file__).with_name("verify-refresh-stack.py")
spec = spec_from_file_location("phase7_refresh_runner", SCRIPT)
assert spec is not None and spec.loader is not None
module = module_from_spec(spec)
spec.loader.exec_module(module)
ROOT = module.ROOT
FRONTEND = module.FRONTEND


class Acceptance(module.Proof):
    def __init__(self, args: argparse.Namespace) -> None:
        super().__init__(args)
        self.artifacts: dict[str, object] = {}
        self.checks: dict[str, bool] = {}

    def execute(self) -> None:
        super().execute()
        self.dc("stop", "worker", "beat")
        self.env["PHASE7_DELIVERY_ENABLED"] = "false"
        dataset = self.driver("seed-public")
        dataset_file = self.output / "dataset.json"
        dataset_file.write_text(json.dumps(dataset, indent=2) + "\n", encoding="utf-8")
        self.env.update(
            E2E_BASE_URL=f"http://127.0.0.1:{self.ingress_port}",
            E2E_DATA_FILE=str(dataset_file),
        )
        for project in ["public", "outage"]:
            print(f"Running required browser project: {project}", flush=True)
            if project == "outage":
                self.dc("stop", "api")
            folder = self.output / project
            folder.mkdir()
            self.env.update(
                E2E_ARTIFACTS=str(folder), E2E_REPORT=str(folder / "results.json")
            )
            result = self.run(
                [
                    "node",
                    str(FRONTEND / "node_modules/@playwright/test/cli.js"),
                    "test",
                    "--config",
                    str(FRONTEND / "playwright.config.ts"),
                    "--project",
                    project,
                ],
                check=False,
                timeout=1200,
            )
            report = json.loads((folder / "results.json").read_text(encoding="utf-8"))
            stats = report["stats"]
            problems = browser_failures(report, project)
            passed = result.returncode == 0 and not problems
            self.checks[project] = passed
            self.artifacts[project] = {
                "stats": stats,
                "inventory_failures": problems,
                "exit_code": result.returncode,
                "cases": [
                    {
                        "title": case["title"],
                        "status": case["status"],
                        "expected_status": case["expectedStatus"],
                        "results": [entry["status"] for entry in case["results"]],
                    }
                    for case in browser_cases(report)
                ],
            }
            print(f"Browser project {project}: {stats}", flush=True)
        self.dc("up", "-d", "--no-deps", "api")
        # Quota saturation is a required browser test. Wait for the unchanged
        # fixed window before measuring representative page loads.
        time.sleep(60)
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            try:
                if self.http("/api/v1/health/ready")[0] == 200:
                    break
            except (OSError, http.client.HTTPException):
                pass
            time.sleep(0.5)
        else:
            raise AssertionError(
                "Fixture API did not recover before performance checks"
            )
        performance = self.output / "lighthouse"
        print("Measuring twelve mobile Lighthouse samples", flush=True)
        result = self.run(
            [
                "node",
                str(FRONTEND / "scripts/measure-public-pages.mjs"),
                self.env["E2E_BASE_URL"],
                str(performance),
                str(dataset_file),
            ],
            check=False,
            timeout=1200,
        )
        report = json.loads((performance / "summary.json").read_text(encoding="utf-8"))
        self.checks["lighthouse"] = (
            result.returncode == 0 and report["passed"] and len(report["samples"]) == 12
        )
        self.artifacts["lighthouse"] = report
        assert all(self.checks.values()), (
            "Browser/accessibility/performance acceptance failed; retained raw reports identify each result"
        )

    def evidence(self, failure: str | None) -> None:
        destination = ROOT / "docs/evidence/phase7/stage7.10"
        destination.mkdir(parents=True, exist_ok=True)
        raw = destination / "raw" / self.project
        raw.mkdir(parents=True, exist_ok=True)
        manifest = {}
        for source in sorted(self.output.rglob("*")):
            if source.is_file() and source.suffix in {".json", ".png"}:
                relative = source.relative_to(self.output)
                target = raw / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                if source.suffix == ".json":
                    target = target.with_suffix(".json.gz")
                    target.write_bytes(gzip.compress(source.read_bytes(), mtime=0))
                else:
                    target.write_bytes(source.read_bytes())
                manifest[relative.as_posix()] = {
                    "source_sha256": module.digest(source),
                    "artifact": target.relative_to(ROOT).as_posix(),
                    "artifact_sha256": module.digest(target),
                }
        sources = [
            ROOT / "docker-compose.refresh.yml",
            ROOT / "backend/tests/phase7_fixture.py",
            *FRONTEND.joinpath("e2e").glob("*.ts"),
            FRONTEND / "playwright.config.ts",
            FRONTEND / "scripts/measure-public-pages.mjs",
            FRONTEND / "package.json",
            FRONTEND / "pnpm-lock.yaml",
            FRONTEND / "next.config.ts",
            SCRIPT,
            Path(__file__),
            Path(__file__).with_name("phase7_requirements.py"),
        ]
        result = {
            "stage": "7.10",
            "base_commit": self.run(["git", "rev-parse", "HEAD"]).stdout.strip(),
            "project": self.project,
            "passed": failure is None
            and all(self.checks.values())
            and len(self.checks) == 3,
            "failure": failure,
            "cleanup_verified": self.cleanup_ok,
            "frontend_source_sha": self.identity,
            "cases": self.cases,
            "timings": self.timings,
            "checks": self.checks,
            "results": self.artifacts,
            "raw_artifacts": manifest,
            "source_sha256": {
                path.relative_to(ROOT).as_posix(): module.digest(path)
                for path in sources
            },
        }
        output = destination / "browser-acceptance.json"
        output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        history = destination / "runs" / (self.project + ".json")
        history.parent.mkdir(exist_ok=True)
        history.write_bytes(output.read_bytes())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-build", action="store_true")
    args = parser.parse_args()
    args.browser_channel = "chromium"
    args.cleanup_project = None
    proof = Acceptance(args)
    failure = "Acceptance did not finish"
    try:
        proof.execute()
        failure = None
    except (
        AssertionError,
        RuntimeError,
        OSError,
        ValueError,
        subprocess.SubprocessError,
    ) as error:
        failure = proof.scrub(f"{type(error).__name__}: {error}")
        print("FAIL " + failure, flush=True)
    finally:
        try:
            proof.cleanup()
        except (
            AssertionError,
            RuntimeError,
            OSError,
            ValueError,
            subprocess.SubprocessError,
        ) as error:
            failure = failure or proof.scrub(f"Cleanup failed: {error}")
        proof.evidence(failure)
    if failure:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
