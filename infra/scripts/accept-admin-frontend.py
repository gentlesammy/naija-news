"""Run both required admin browser lanes serially and retain a fresh ledger."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from phase8a_evidence import live_failures, synthetic_failures

ROOT = Path(__file__).resolve().parents[2]


def source_identity(git):
    revision = subprocess.check_output(  # noqa: S603 - fixed arguments and Git executable
        [git, "rev-parse", "HEAD"],
        cwd=ROOT,
        text=True,
    ).strip()
    names = subprocess.check_output(  # noqa: S603 - fixed source inventory command
        [
            git,
            "ls-files",
            "-coz",
            "--exclude-standard",
            "--",
            "frontend",
            "backend/app",
            "backend/tests",
            "docs/openapi",
            "infra",
            "docker-compose.admin-acceptance.yml",
        ],
        cwd=ROOT,
    )
    snapshot = hashlib.sha256()
    for name in sorted(set(names.split(b"\0")) - {b""}):
        path = ROOT / name.decode()
        if path.is_file():
            snapshot.update(name + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    return {"revision": revision, "source_sha256": snapshot.hexdigest()}


def read_report(path, validate):
    try:
        return validate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        return [f"Missing or invalid evidence ({type(error).__name__})"]


def run(arguments, path, *, environment=None, timeout=1800):
    print(f"Running {path.stem}. Evidence: {path}", flush=True)
    with path.open("w", encoding="utf-8") as output:
        try:
            return subprocess.run(  # noqa: S603 - fixed verification tools and arguments
                arguments,
                cwd=ROOT,
                env=environment,
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
                timeout=timeout,
                check=False,
            ).returncode
        except (OSError, subprocess.TimeoutExpired) as error:
            output.write(f"\nRunner error: {type(error).__name__}\n")
            return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend-image", default="naijanews-backend:dev")
    parser.add_argument("--container-browser-image")
    args = parser.parse_args()
    output = ROOT / "backend/test-results/phase8a-browser" / uuid4().hex[:12]
    git = shutil.which("git")
    if not git:
        parser.error("git must be available on PATH")
    ledger = {
        "schema_version": 1,
        "started_at": datetime.now(UTC).isoformat(),
        **source_identity(git),
        "lanes": {},
    }
    output.mkdir(parents=True, exist_ok=False)
    pnpm = shutil.which("pnpm.cmd" if os.name == "nt" else "pnpm")
    if not pnpm:
        parser.error("pnpm must be available on PATH")
    frontend = [pnpm, "--dir", "frontend"]
    report_path = output / "synthetic-results.json"
    env = {
        **os.environ,
        "ADMIN_BROWSER_REPORT": str(report_path),
        "ADMIN_BROWSER_OUTPUT": str(output / "synthetic-artifacts"),
    }
    build = run([*frontend, "build"], output / "production-build.log")
    synthetic = (
        run(
            [*frontend, "exec", "playwright", "test", "--config", "playwright.admin.config.ts"],
            output / "synthetic-browser.log",
            environment=env,
        )
        if build == 0
        else 1
    )
    failures = read_report(report_path, synthetic_failures)
    if build != 0:
        failures.insert(0, "Synthetic production build failed")
    if synthetic != 0:
        failures.insert(0, "Synthetic browser runner exited unsuccessfully")
    ledger["lanes"]["synthetic"] = {
        "status": "failed" if failures else "passed",
        "problems": failures,
    }

    https_root = output / "https"
    arguments = [
        sys.executable,
        "infra/scripts/verify-admin-stack.py",
        "--backend-image",
        args.backend_image,
        "--evidence-root",
        str(https_root),
    ]
    if args.container_browser_image:
        arguments.extend(["--container-browser-image", args.container_browser_image])
    # The lab bounds its operations and owns teardown in its finally block.
    live = run(arguments, output / "https-stack.log", timeout=None)
    artifacts = list(https_root.glob("*/evidence.json"))
    live_problems = (
        read_report(artifacts[0], live_failures)
        if len(artifacts) == 1
        else ["Expected exactly one owned HTTPS report"]
    )
    if live != 0:
        live_problems.insert(0, "HTTPS runner exited unsuccessfully")
    ledger["lanes"]["https"] = {
        "status": "failed" if live_problems else "passed",
        "problems": live_problems,
        "report": artifacts[0].relative_to(output).as_posix() if len(artifacts) == 1 else None,
    }
    (output / "acceptance.json").write_text(json.dumps(ledger, indent=2) + "\n", encoding="utf-8")
    for lane, result in ledger["lanes"].items():
        print(f"{lane}: {result['status']}", flush=True)
        for problem in result["problems"]:
            print(problem, flush=True)
    print(f"Evidence: {output / 'acceptance.json'}", flush=True)
    return 1 if failures or live_problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
