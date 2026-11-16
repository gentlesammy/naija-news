"""Build and verify the standalone Stage 7.9 stack; never merge development Compose.

Requires Docker images naijanews-backend:dev/naijanews-frontend, installed frontend
dependencies and an owned Playwright browser. All generated credentials stay in
child-process environments. Cleanup removes only this invocation's Compose project.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import queue
import re
import secrets
import subprocess
import sys
import threading
import time
from email.utils import parsedate_to_datetime
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
PREFIX = "naijanews-refresh-"
LABEL = "dev.naijanews.phase7.source-sha"
DENIED_PATHS = (
    "/internal",
    "/internal/",
    "/internal/revalidate",
    "/INTERNAL/revalidate",
    "//internal//revalidate",
    "/%69nternal/revalidate",
    "/internal%2frevalidate",
    "/%2finternal/revalidate",
    "/a/../internal/revalidate",
    "/%2e/internal/revalidate",
    "/%2569nternal/revalidate",
    "/internal%252frevalidate",
    "/internal%5crevalidate",
    "/internal\\revalidate",
    "/internal%3frevalidate",
    "/internal/revalidate?test=1",
)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def frontend_identity() -> str:
    paths = sorted(
        [
            *FRONTEND.joinpath("src").rglob("*"),
            *FRONTEND.joinpath("public").rglob("*"),
            FRONTEND / "next.config.ts",
            FRONTEND / "tsconfig.json",
            FRONTEND / "package.json",
            FRONTEND / "pnpm-lock.yaml",
            ROOT / "infra/refresh/Dockerfile.frontend",
        ]
    )
    payload = "\n".join(
        f"{path.relative_to(ROOT).as_posix()}:{digest(path)}"
        for path in paths
        if path.is_file()
    )
    return hashlib.sha256(payload.encode()).hexdigest()


class Proof:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.project = args.cleanup_project or PREFIX + uuid4().hex[:12]
        self.output = ROOT / "backend/test-results" / self.project
        self.output.mkdir(parents=True, exist_ok=bool(args.cleanup_project))
        self.empty_env = self.output / "empty.env"
        self.empty_env.write_text("# No development environment file is loaded.\n")
        self.identity = frontend_identity()
        self.env = {
            **os.environ,
            "PHASE7_DATABASE_PASSWORD": secrets.token_hex(24),
            "PHASE7_REDIS_PASSWORD": secrets.token_hex(24),
            "PHASE7_APP_SECRET": secrets.token_hex(32),
            "PHASE7_SIGNING_SECRET": secrets.token_hex(32),
            "PHASE7_RECEIVER_SECRET": "",
            "PHASE7_DELIVERY_ENABLED": "false",
            "PHASE7_FRONTEND_SHA": self.identity,
        }
        self.env["PHASE7_RECEIVER_SECRET"] = self.env["PHASE7_SIGNING_SECRET"]
        self.compose = [
            "docker",
            "compose",
            "--ansi",
            "never",
            "--env-file",
            str(self.empty_env),
            "-f",
            str(ROOT / "docker-compose.refresh.yml"),
            "-p",
            self.project,
        ]
        self.cases: list[dict[str, object]] = []
        self.timings: dict[str, object] = {}
        self.browser: subprocess.Popen[str] | None = None
        self.browser_events: queue.Queue[dict[str, object]] = queue.Queue()
        self.ingress_port = 0
        self.topology: dict[str, object] = {}
        self.cleanup_ok = False

    def scrub(self, text: str) -> str:
        for key, value in self.env.items():
            if (
                key.startswith("PHASE7_")
                and key.endswith(("SECRET", "PASSWORD"))
                and value
            ):
                text = text.replace(value, "[redacted]")
        return text

    def run(
        self, args: list[str], *, check: bool = True, timeout: float = 300
    ) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(
            args,
            check=False,
            cwd=ROOT,
            env=self.env,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
        )
        with (self.output / "commands.log").open("a", encoding="utf-8") as log:
            log.write(self.scrub(" ".join(args) + "\n" + result.stdout + "\n"))
        if check and result.returncode:
            raise RuntimeError(
                self.scrub(
                    f"Command failed ({result.returncode}): {' '.join(args)}\n{result.stdout[-6000:]}"
                )
            )
        return result

    def dc(self, *args: str, **kwargs: object) -> subprocess.CompletedProcess[str]:
        return self.run([*self.compose, *args], **kwargs)

    def driver(self, *args: str) -> dict[str, object]:
        text = self.dc("run", "--rm", "--no-deps", "driver", *args).stdout
        results = [
            line.removeprefix("PHASE7_RESULT ")
            for line in text.splitlines()
            if line.startswith("PHASE7_RESULT ")
        ]
        if len(results) != 1:
            raise RuntimeError("Fixture driver did not produce one result")
        return json.loads(results[0])

    def record(self, name: str, **evidence: object) -> None:
        self.cases.append({"name": name, "passed": True, **evidence})
        print("PASS " + name, flush=True)

    def http(
        self, path: str, *, method: str = "GET"
    ) -> tuple[int, dict[str, str], str]:
        connection = http.client.HTTPConnection(
            "127.0.0.1", self.ingress_port, timeout=10
        )
        try:
            connection.request(
                method, path, headers={"User-Agent": "Phase7-owned-ingress-proof"}
            )
            response = connection.getresponse()
            return (
                response.status,
                {key.lower(): value for key, value in response.getheaders()},
                response.read().decode("utf-8", errors="replace"),
            )
        finally:
            connection.close()

    def receipts(self) -> list[dict[str, int]]:
        text = self.dc("logs", "--no-color", "--no-log-prefix", "frontend").stdout
        return [
            json.loads(line.split("PHASE7_RECEIVER ", 1)[1])
            for line in text.splitlines()
            if "PHASE7_RECEIVER " in line
        ]

    def wait_receipt(
        self, since: int, status: int, timeout: float = 45
    ) -> dict[str, int]:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for event in self.receipts()[since:]:
                if event["status"] == status:
                    return event
            time.sleep(0.3)
        raise AssertionError(f"No receiver HTTP {status} event before deadline")

    def wait_drain(self) -> dict[str, object]:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            state = self.pending_state()
            if state["pending"] == state["due"] == state["inflight"] == 0:
                return state
            time.sleep(0.5)
        raise AssertionError("Revalidation did not drain its pending revisions")

    def pending_state(self) -> dict[str, int]:
        # Read-only observation in the disposable Redis service avoids repeated
        # Flask startup costs on Windows bind mounts.
        script = "REDISCLI_AUTH=\"$PHASE7_REDIS_PASSWORD\" redis-cli --no-auth-warning --json EVAL \"return {redis.call('HLEN', KEYS[1]),redis.call('ZCARD', KEYS[2]),redis.call('HLEN', KEYS[3])}\" 3 revalidate:pending revalidate:due revalidate:inflight"
        values = json.loads(self.dc("exec", "-T", "redis", "sh", "-c", script).stdout)
        return dict(zip(["pending", "due", "inflight"], values, strict=True))

    def article_reads(self) -> int:
        logs = self.dc("logs", "--no-color", "--no-log-prefix", "api").stdout
        return sum(
            '"logger": "app.access"' in line and '"path": "/api/v1/articles"' in line
            for line in logs.splitlines()
        )

    def start_browser(self) -> None:
        self.browser = subprocess.Popen(
            [
                "node",
                "scripts/verify-refresh-banner.mjs",
                f"http://127.0.0.1:{self.ingress_port}",
                str(self.output / "banner.json"),
                self.args.browser_channel,
            ],
            cwd=FRONTEND,
            env=self.env,
            text=True,
            encoding="utf-8",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        def listen() -> None:
            assert self.browser is not None and self.browser.stdout is not None
            for line in self.browser.stdout:
                value = json.loads(line)
                self.browser_events.put(value)

        threading.Thread(target=listen, daemon=True).start()
        event = self.browser_events.get(timeout=30)
        assert event["event"] == "ready", event
        self.timings["browser_ready"] = event

    def boundary(self) -> None:
        config = json.loads(self.dc("config", "--format", "json").stdout)
        assert not config.get("volumes") and config["networks"]["default"]["internal"]
        services = config["services"]
        assert not config["networks"]["edge"].get("internal", False)
        assert all(
            "edge" not in service.get("networks", {})
            for name, service in services.items()
            if name != "ingress"
        )
        assert [name for name, value in services.items() if value.get("ports")] == [
            "ingress"
        ]
        assert services["ingress"]["ports"][0]["host_ip"] == "127.0.0.1"
        forbidden_mounts = []
        for name, service in services.items():
            for mount in service.get("volumes", []):
                if mount["type"] == "volume" or str(mount.get("source", "")).endswith(
                    ".env"
                ):
                    forbidden_mounts.append(name)
        assert not forbidden_mounts
        ids = self.dc("ps", "--all", "--quiet").stdout.split()
        inspected = json.loads(self.run(["docker", "inspect", *ids]).stdout)
        for container in inspected:
            assert (
                container["Config"]["Labels"]["com.docker.compose.project"]
                == self.project
            )
            name = container["Config"]["Labels"]["com.docker.compose.service"]
            bindings = container["HostConfig"]["PortBindings"] or {}
            assert not bindings or name == "ingress"
            assert not any(mount["Type"] == "volume" for mount in container["Mounts"])
        self.topology = {
            "internal_network": True,
            "published_service": "ingress",
            "bind_address": "127.0.0.1",
            "private_services_have_no_host_ports": True,
            "named_data_volumes": False,
            "edge_network_members": ["ingress"],
            "containers": [
                {
                    "id": container["Id"],
                    "service": container["Config"]["Labels"][
                        "com.docker.compose.service"
                    ],
                    "image_id": container["Image"],
                }
                for container in inspected
            ],
        }
        denial_cases = []
        for method in ["GET", "POST", "HEAD", "OPTIONS"]:
            for path in DENIED_PATHS:
                status, _, _ = self.http(path, method=method)
                assert status == 403, (path, method, status)
                denial_cases.append({"method": method, "path": path, "status": status})
        self.record(
            "public internal-path denial and no published-port bypass",
            paths=denial_cases,
            topology=self.topology,
        )
        gates = self.driver("gates")
        assert gates["unsigned"] == gates["wrong"] == 401 and gates["valid"] == 204
        assert len(gates["configuration"]["rejected"]) == 3
        self.record(
            "private receiver authentication and unsafe configuration fail closed"
        )

    def execute(self) -> None:
        print("Owned refresh project: " + self.project, flush=True)
        for image in ["naijanews-backend:dev", "naijanews-frontend:latest"]:
            self.run(["docker", "image", "inspect", image])
        if not self.args.skip_build:
            print(
                "Building the production fixture frontend before starting data services",
                flush=True,
            )
            self.dc("build", "frontend", timeout=600)
        image = json.loads(
            self.run(
                ["docker", "image", "inspect", "naijanews-frontend:refresh-acceptance"]
            ).stdout
        )[0]
        assert image["Config"]["Labels"][LABEL] == self.identity, (
            "Fixture image is stale; rerun without --skip-build"
        )
        self.dc("up", "-d", "--wait", "postgres", "redis")
        self.dc("run", "--rm", "--no-deps", "migrate")
        seed = self.driver("seed")
        assert (
            seed["state"]["revision"] == "c650001"
            and not seed["state"]["delivery_enabled"]
        )
        self.record(
            "empty isolated database migrated and seven-stage seed ingested with delivery disabled"
        )
        self.dc("up", "-d", "--no-deps", "api", "frontend", "ingress")
        address = self.dc("port", "ingress", "8080").stdout.strip()
        self.ingress_port = int(address.rsplit(":", 1)[1])
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            try:
                if (
                    self.http("/api/v1/health/ready")[0] == 200
                    and self.http("/")[0] == 200
                ):
                    break
            except (OSError, http.client.HTTPException):
                pass
            time.sleep(0.5)
        else:
            raise AssertionError("Owned public ingress did not become ready")
        self.dc("exec", "-T", "ingress", "nginx", "-t")
        self.boundary()
        # Only now may automatic producers, workers and recovery delivery start.
        self.env["PHASE7_DELIVERY_ENABLED"] = "true"
        self.dc("up", "-d", "--no-deps", "worker", "beat")
        self.start_browser()
        before = len(self.receipts())
        clock_started = int(time.time() * 1000)
        clock_status, clock_headers, _ = self.http("/api/v1/health/ready")
        clock_ended = int(time.time() * 1000)
        server_second = int(
            parsedate_to_datetime(clock_headers["date"]).timestamp() * 1000
        )
        assert clock_status == 200 and clock_ended - clock_started < 2000
        assert (
            clock_started - 1000 <= server_second + 999
            and server_second <= clock_ended + 1000
        )
        clock_upper = max(0, server_second + 999 - clock_started)
        self.timings["clock"] = {
            "host_request_started_at_ms": clock_started,
            "host_response_at_ms": clock_ended,
            "server_date_at_ms": server_second,
            "elapsed_upper_adjustment_ms": clock_upper,
        }
        status, headers, html = self.http("/categories/politics")
        assert (
            status == 200
            and "no-store" in headers["cache-control"]
            and "Phase7 seed" in html
        )
        cached_reads = self.article_reads()
        assert cached_reads > 0
        self.http("/categories/politics")
        assert self.article_reads() == cached_reads, "First-page news was not cached"
        origin_status, origin_headers, _ = self.http(
            "/api/v1/articles?category=politics&limit=20"
        )
        assert origin_status == 200 and "public" in origin_headers["cache-control"]
        original_deadline = int(
            parsedate_to_datetime(origin_headers["expires"]).timestamp() * 1000
        )
        self.record(
            "fresh article envelopes are reused before timed signed invalidation",
            article_reads=cached_reads,
            origin_cache_control=origin_headers["cache-control"],
            origin_expires_at_ms=original_deadline,
        )
        live = self.driver("ingest", "--label", "live-arrival")
        committed = live["commits"][0]["at_ms"]
        assert live["broker_publications"] == 1
        receipt = self.wait_receipt(before, 204, timeout=15)
        deadline = committed / 1000 + 15
        first_visible = None
        while time.time() < deadline:
            status, headers, html = self.http("/categories/politics")
            if status == 200 and "Phase7 live-arrival" in html:
                first_visible = int(time.time() * 1000)
                break
            time.sleep(0.2)
        assert first_visible is not None, (
            "New category headline missed the 15-second target"
        )
        assert "no-store" in headers["cache-control"]
        assert 0 <= first_visible - committed + clock_upper <= 15000
        assert first_visible + clock_upper < original_deadline, (
            "TTL fallback could mask webhook freshness"
        )
        self.timings["live"] = {
            "commit_at_ms": committed,
            "receiver": receipt,
            "first_category_response_at_ms": first_visible,
            "commit_to_server_ms": first_visible - committed,
            "commit_to_server_upper_ms": first_visible - committed + clock_upper,
        }
        self.record(
            "normal commit, Celery and signed receiver make category HTML fresh within 15 seconds",
            **self.timings["live"],
        )
        banner = self.browser_events.get(timeout=60)
        assert (
            banner["event"] == "banner"
            and 0 <= banner["at_ms"] - committed + clock_upper <= 60000
        ), banner
        refreshed = self.browser_events.get(timeout=30)
        assert refreshed["event"] == "refreshed", refreshed
        assert self.browser is not None and self.browser.wait(timeout=15) == 0
        self.timings["live"]["banner"] = banner
        self.timings["live"]["commit_to_banner_ms"] = banner["at_ms"] - committed
        self.timings["live"]["commit_to_banner_upper_ms"] = (
            banner["at_ms"] - committed + clock_upper
        )
        self.record(
            "real visible browser announces within 60 seconds and refresh replaces the snapshot",
            banner=banner,
            refreshed=refreshed,
        )
        self.wait_drain()
        before = len(self.receipts())
        initial = self.driver("state")
        rolled_back = self.driver("ingest", "--label", "rolled-back", "--rollback")
        assert rolled_back["state"]["articles"] == initial["articles"]
        assert rolled_back["state"]["global_version"] == initial["global_version"]
        assert rolled_back["broker_publications"] == 0
        time.sleep(11)
        assert len(self.receipts()) == before
        self.record(
            "rolled-back ingestion publishes no versions, broker message or webhook"
        )
        self.dc("stop", "worker", "beat")
        before = len(self.receipts())
        burst = self.driver("ingest", "--label", "burst", "--count", "30")
        span = burst["commits"][-1]["at_ms"] - burst["commits"][0]["at_ms"]
        assert span < 10000 and burst["broker_publications"] == 1, {
            "commit_span_ms": span,
            "broker_publications": burst["broker_publications"],
        }
        self.dc("up", "-d", "--no-deps", "worker", "beat")
        self.wait_receipt(before, 204)
        self.wait_drain()
        delivered = self.receipts()[before:]
        unique_pending = burst["state"]["pending"]
        # Each newly introduced story tag has its own ten-second deadline. Do not
        # assume that distinct scopes become due in the same HTTP batch. The
        # producer coalesces 30 commits into one schedule and one pending revision
        # per scope; real consumers must drain every scope with bounded delivery.
        assert 1 <= len(delivered) <= unique_pending
        assert all(event["status"] == 204 for event in delivered)
        self.record(
            "30 real ingestion commits coalesce producer work and drain bounded per-tag delivery",
            commits=30,
            commit_span_ms=span,
            broker_publications=1,
            unique_pending_tags=unique_pending,
            http_batches=len(delivered),
        )
        self.dc("stop", "worker", "beat")
        before = len(self.receipts())
        self.driver("ingest", "--label", "retry")
        good_secret = self.env["PHASE7_SIGNING_SECRET"]
        self.env["PHASE7_SIGNING_SECRET"] = secrets.token_hex(32)
        self.dc("up", "-d", "--no-deps", "--force-recreate", "worker")
        failed = self.wait_receipt(before, 401)
        self.dc("stop", "worker")
        pending = self.pending_state()
        assert pending["pending"] > 0
        self.env["PHASE7_SIGNING_SECRET"] = good_secret
        self.dc("up", "-d", "--no-deps", "--force-recreate", "worker", "beat")
        recovered = self.wait_receipt(before, 204)
        self.wait_drain()
        self.record(
            "mismatched signing secret preserves pending work and retry succeeds after repair",
            failed_receipt=failed,
            recovered_receipt=recovered,
        )
        self.dc("stop", "worker", "beat")
        before = len(self.receipts())
        lost = self.driver("ingest", "--label", "lost-enqueue", "--lost-enqueue")
        assert (
            lost["broker_publications"] == 0
            and lost["state"]["pending"] > 0
            and not lost["state"]["scheduled"]
        )
        self.dc("up", "-d", "--no-deps", "worker", "beat")
        self.wait_receipt(before, 204)
        self.wait_drain()
        self.record("normal five-second beat sweep recovers a lost broker publication")
        assert self.http("/internal/revalidate", method="POST")[0] == 403
        self.record("public receiver remains denied after isolated delivery activation")

    def cleanup(self) -> None:
        if self.browser is not None and self.browser.poll() is None:
            self.browser.terminate()
            try:
                self.browser.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.browser.kill()
                self.browser.wait(timeout=5)
        try:
            logs = self.dc("logs", "--no-color", check=False).stdout
            (self.output / "stack.log").write_text(self.scrub(logs), encoding="utf-8")
        finally:
            # The target is generated, exact and never derived from user input.
            assert (
                self.project.startswith(PREFIX)
                and len(self.project) == len(PREFIX) + 12
            )
            # Default down omits known-but-inactive delivery profile services.
            self.dc("--profile", "*", "down", "--remove-orphans")
            remaining = self.run(
                [
                    "docker",
                    "ps",
                    "--all",
                    "--quiet",
                    "--filter",
                    "label=com.docker.compose.project=" + self.project,
                ]
            ).stdout.strip()
            assert not remaining
            networks = self.run(
                [
                    "docker",
                    "network",
                    "ls",
                    "--quiet",
                    "--filter",
                    "label=com.docker.compose.project=" + self.project,
                ]
            ).stdout.strip()
            assert not networks
            self.cleanup_ok = True

    def evidence(self, failure: str | None) -> None:
        sources = [
            ROOT / "docker-compose.refresh.yml",
            ROOT / "frontend/package.json",
            ROOT / "frontend/pnpm-lock.yaml",
            ROOT / "frontend/scripts/verify-refresh-banner.mjs",
            ROOT / "backend/tests/phase7_fixture.py",
            ROOT / "backend/tests/fixtures/feeds/phase7_refresh.xml",
            *ROOT.joinpath("infra/refresh").rglob("*"),
            ROOT / "infra/nginx/refresh-acceptance.conf",
            Path(__file__),
        ]
        result = {
            "stage": "7.9",
            "base_commit": self.run(["git", "rev-parse", "HEAD"]).stdout.strip(),
            "project": self.project,
            "frontend_source_sha": self.identity,
            "passed": failure is None,
            "failure": failure,
            "cleanup_verified": self.cleanup_ok,
            "timings": self.timings,
            "cases": self.cases,
            "scope": "disposable HTTP-only local protected ingress; no development/production activation or TLS/AWS acceptance",
            "source_sha256": {
                str(path.relative_to(ROOT).as_posix()): digest(path)
                for path in sorted(sources)
                if path.is_file()
            },
        }
        output = ROOT / "docs/evidence/phase7/stage7.9/refresh-stack.json"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        history = output.parent / "runs" / (self.project + ".json")
        history.parent.mkdir(exist_ok=True)
        history.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--skip-build",
        action="store_true",
        help="Require an exact source-matching existing fixture image",
    )
    parser.add_argument(
        "--browser-channel", default="msedge" if sys.platform == "win32" else "chromium"
    )
    parser.add_argument(
        "--cleanup-project",
        help="Remove only an exact previously printed disposable refresh project",
    )
    args = parser.parse_args()
    if args.cleanup_project and not re.fullmatch(
        re.escape(PREFIX) + "[0-9a-f]{12}", args.cleanup_project
    ):
        parser.error(
            "Cleanup requires an exact naijanews-refresh-<12 lowercase hex> project"
        )
    proof = Proof(args)
    if args.cleanup_project:
        proof.cleanup()
        output = (
            ROOT
            / "docs/evidence/phase7/stage7.9"
            / ("cleanup-" + proof.project + ".json")
        )
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(
                {
                    "project": proof.project,
                    "cleanup_verified": proof.cleanup_ok,
                    "method": "all-profile Compose down; exact container and network label checks",
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        print("Verified cleanup of " + proof.project)
        return
    failure = "Verification did not finish"
    try:
        proof.execute()
        failure = None
    except (
        AssertionError,
        RuntimeError,
        OSError,
        ValueError,
        subprocess.SubprocessError,
        queue.Empty,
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
            failure = failure or proof.scrub(
                f"Cleanup failed: {type(error).__name__}: {error}"
            )
            print("FAIL " + failure, flush=True)
        proof.evidence(failure)
    if failure:
        raise SystemExit(1)
    print("All Stage 7.9 cases passed; owned containers/network removed", flush=True)


if __name__ == "__main__":
    main()
