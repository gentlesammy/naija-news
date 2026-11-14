"""Run the complete disposable fixture -> Gunicorn -> real HTTP benchmark."""

import argparse
import importlib.metadata
import itertools
import json
import logging
import math
import os
import platform
import pstats
import statistics
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from http.client import HTTPConnection
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from app import create_app
from app.core.cache import invalidate_after_commit
from app.core.public_versions import encode_update_version
from app.extensions import db
from app.services.arrivals import read_state
from benchmarks.fixture import load_fixture
from benchmarks.plans import capture_plans
from benchmarks.search_workload import manifest, run_matrix

_REQUESTS = itertools.count()
_NONCES = itertools.count()
logger = logging.getLogger(__name__)


def write_json(path: Path, data: object) -> None:
    path.write_text(
        json.dumps(data, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8"
    )


def http_get(path: str, *, headers: dict[str, str] | None = None) -> dict[str, Any]:
    peer_id = next(_REQUESTS) % 60_000
    peer = f"127.1.{peer_id // 250}.{peer_id % 250 + 1}"
    connection = HTTPConnection("127.0.0.1", 8000, timeout=60, source_address=(peer, 0))
    try:
        started = time.perf_counter_ns()
        connection.request("GET", path, headers=headers or {})
        response = connection.getresponse()
        body = response.read()
        elapsed = (time.perf_counter_ns() - started) / 1_000_000
        return {
            "status": response.status,
            "headers": dict(response.getheaders()),
            "data": json.loads(body) if body else None,
            "bytes": len(body),
            "ms": elapsed,
            "sql": int(response.getheader("X-Benchmark-SQL-Statements", "0")),
        }
    finally:
        connection.close()


def percentile(values: list[float], quantile: float) -> float:
    return sorted(values)[max(0, math.ceil(len(values) * quantile) - 1)]


def measured_case(
    name: str,
    operation: Callable[[], dict[str, Any]],
    *,
    samples: int,
    warmup: int,
    concurrency: int,
    expected_count: int | None,
    cached: bool | None,
    threshold_ms: float,
    diagnostic: Callable[[], object] | None = None,
) -> dict[str, Any]:
    def validated(index: int) -> dict[str, Any]:
        response = operation()
        if response["status"] not in ({200, 304} if name == "articles_conditional" else {200}):
            raise RuntimeError(f"{name}: unexpected HTTP {response['status']}")
        if expected_count is not None and response["data"]["data"]["new_count"] != expected_count:
            raise RuntimeError(
                f"{name}: polling count differs from the synthetic committed boundary"
            )
        if cached is True and response["sql"] != 0:
            raise RuntimeError(f"{name}: a measured warm response queried the database")
        if cached is False and response["sql"] == 0:
            raise RuntimeError(f"{name}: an intended uncached response reused a representation")
        return response

    # Parallel warm-up exercises all worker processes before the timed sample set.
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        list(pool.map(validated, range(warmup)))
        # Profile the warmed scenario, outside both the interval and sample set.
        # Startup profiles mostly measure imports/mapper setup on an arbitrary worker.
        if diagnostic is not None:
            diagnostic()
        start = time.perf_counter()
        responses = list(pool.map(validated, range(samples)))
        elapsed = time.perf_counter() - start
    values = [r["ms"] for r in responses]
    p95 = percentile(values, 0.95)
    return {
        "name": name,
        "concurrency": concurrency,
        "samples": samples,
        "warmup": warmup,
        "elapsed_seconds": elapsed,
        "requests_per_second": samples / elapsed,
        "minimum_ms": min(values),
        "median_ms": statistics.median(values),
        "p95_ms": p95,
        "maximum_ms": max(values),
        "threshold_ms": threshold_ms,
        "target_passed": p95 < threshold_ms,
        "latencies_ms": values,
        "http_statuses": dict(Counter(str(r["status"]) for r in responses)),
        "sql_statement_counts": dict(Counter(str(r["sql"]) for r in responses)),
        "response_bytes": {
            "min": min(r["bytes"] for r in responses),
            "max": max(r["bytes"] for r in responses),
        },
    }


def resource_info() -> dict[str, Any]:
    cgroup = Path("/sys/fs/cgroup")

    def read(name: str) -> str | None:
        path = cgroup / name
        return path.read_text().strip() if path.exists() else None

    model = next(
        (
            line.split(":", 1)[1].strip()
            for line in Path("/proc/cpuinfo").read_text().splitlines()
            if line.startswith("model name")
        ),
        "unknown",
    )
    return {
        "platform": platform.platform(),
        "architecture": platform.machine(),
        "cpu_model": model,
        "logical_cpus": os.cpu_count(),
        "cgroup_cpu_max": read("cpu.max"),
        "cgroup_memory_max": read("memory.max"),
        "python": platform.python_version(),
        "versions": {
            p: importlib.metadata.version(p)
            for p in ("flask", "gunicorn", "sqlalchemy", "psycopg", "redis", "flask-limiter")
        },
        "configured_limits": {
            "api_and_driver": {"cpus": 2, "memory_bytes": 2 * 1024**3},
            "postgres": {"cpus": 1.5, "memory_bytes": 2 * 1024**3},
            "redis": {"cpus": 0.5, "memory_bytes": 256 * 1024**2},
        },
    }


def run(args: argparse.Namespace) -> bool:
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    app = create_app("testing", {"LOG_LEVEL": "INFO", "LOG_JSON": True})
    as_of = (
        datetime.fromisoformat(args.as_of)
        if args.as_of
        else datetime.now(UTC).replace(microsecond=0)
    )
    if as_of.utcoffset() is None:
        raise ValueError("Benchmark reference time must include a timezone")
    as_of = as_of.astimezone(UTC)
    fixture = load_fixture(app, disposable=args.disposable, as_of=as_of)
    write_json(output / "fixture.json", fixture)
    logger.info("fixture_committed_and_analyzed")
    try:
        expected = manifest(app, as_of) if args.suite != "phase4" else {}
        write_json(output / "search-manifest.json", expected)
        plans = capture_plans(app, search_enabled=bool(expected))
    except Exception as exc:
        write_json(
            output / "preflight-error.json",
            {
                "error_type": type(exc).__name__,
                "phase": "semantics-and-plans",
                "at": datetime.now(UTC).isoformat(),
            },
        )
        raise
    write_json(output / "query-plans.json", plans)
    logger.info("query_plans_captured")
    environment = resource_info()
    host = output / "host.txt"
    environment["docker_host"] = (
        host.read_text(encoding="utf-8-sig").strip() if host.exists() else None
    )
    report: dict[str, Any] = {
        "schema_version": 2,
        "started_at": datetime.now(UTC).isoformat(),
        "fixture": fixture,
        "environment": environment,
        "transport": "HTTP/1.1 over Linux loopback; DB/Redis on isolated bridge",
        "gunicorn": {"workers": 3, "worker_class": "sync", "threads": 1},
        "application_config": {
            "mode": "testing",
            "request_log_level": "WARNING",
            "rate_limit_enabled": True,
            "response_cache_enabled": True,
        },
        "timing": "client connect/send through full body receipt; JSON validation afterwards",
        "rate_policy": "120/minute news and 30/minute search; 60000 bound loopback socket peers",
        "cache_policy": "enabled; cold variants use unique valid since/cursors",
        "primary_concurrency": 1,
        "runs": [],
        "suite": args.suite,
        "fts_selective_gin_used": plans["fts_selective_gin_used"],
        "search_runs": [],
        "search_measurement": {
            "query_variants": "quoted whitespace; PostgreSQL verifies identical tsquery",
            "cold": "fresh query variant and capture; continuation setup outside timing",
            "warm": "stable lane variants; all priming completes before each timed batch",
            "cleanup": "outside timed batches; warm entries retained within each cell",
            "epoch_misses": "retained in raw attempts; extra samples obtain requested hit count",
            "sql_counts": "SQLAlchemy statement events; excludes DBAPI timeout controls and FETCH",
        },
    }
    server_log = output / "gunicorn.log"
    profile_dir = output.resolve() / "profiles"
    profile_dir.mkdir(mode=0o700)
    with server_log.open("w", encoding="utf-8") as log:
        command = [
            sys.executable,
            "-m",
            "gunicorn",
            "--bind",
            "127.0.0.1:8000",
            "--workers",
            "3",
            "--worker-class",
            "sync",
            "--timeout",
            "90",
            "--access-logfile",
            "/dev/null",
            "benchmarks.server:app",
        ]
        # Fixed interpreter and argument list; no shell or caller-supplied executable.
        process = subprocess.Popen(  # noqa: S603
            command,
            stdout=log,
            stderr=subprocess.STDOUT,
            env={**os.environ, "BENCHMARK_PROFILE_DIR": str(profile_dir)},
        )
        try:
            deadline = time.monotonic() + 90
            while True:
                if process.poll() is not None:
                    raise RuntimeError(
                        "Gunicorn exited before becoming ready; inspect its benchmark log"
                    )
                try:
                    if http_get("/api/v1/health")["status"] == 200:
                        break
                except OSError:
                    pass
                if time.monotonic() >= deadline:
                    raise RuntimeError("Benchmark Gunicorn readiness deadline exceeded")
                time.sleep(0.2)
            with app.app_context():
                state = read_state()
                tokens = {
                    n: encode_update_version(
                        state.generation,
                        max(0, state.watermark - n),
                        expires_at=datetime.now(UTC) + timedelta(hours=24),
                        secret=app.config["SECRET_KEY"],
                    )
                    for n in (0, 100, 10_000)
                }
                db.session.remove()
            http_get("/api/v1/articles?limit=20")
            for concurrency in args.concurrency if args.suite != "phase5" else []:
                for name in (
                    "articles_cached",
                    "articles_uncached",
                    "articles_filtered_uncached",
                    "articles_page_uncached",
                    "articles_conditional",
                    "updates_quiet",
                    "updates_recent",
                    "updates_catchup",
                ):
                    with app.app_context():
                        invalidate_after_commit(["global"])
                        db.session.commit()
                    conditional = http_get("/api/v1/articles?limit=20")
                    etag = conditional["headers"].get("ETag")
                    if conditional["status"] != 200 or etag is None:
                        raise RuntimeError("Could not prime the production response cache")

                    def operation(case=name, supplied_etag=etag, *, diagnostic=False):
                        headers = {"X-Benchmark-Profile": case} if diagnostic else {}
                        if case.startswith("updates_"):
                            count = {
                                "updates_quiet": 0,
                                "updates_recent": 100,
                                "updates_catchup": 10_000,
                            }[case]
                            return http_get(
                                "/api/v1/updates?" + urlencode({"since": tokens[count]}),
                                headers=headers,
                            )
                        if case == "articles_cached":
                            return http_get("/api/v1/articles?limit=20", headers=headers)
                        if case == "articles_conditional":
                            return http_get(
                                "/api/v1/articles?limit=20",
                                headers={**headers, "If-None-Match": supplied_etag},
                            )
                        bound = (
                            as_of - timedelta(days=8) + timedelta(microseconds=next(_NONCES))
                        ).isoformat()
                        query = {"limit": 20, "since": bound}
                        if case == "articles_filtered_uncached":
                            query.update(category="bench-cat-02", tag="bench-tag-014")
                        if case == "articles_page_uncached":
                            first = http_get("/api/v1/articles?" + urlencode(query))
                            if first["status"] != 200:
                                raise RuntimeError("Could not obtain the cold continuation cursor")
                            query["cursor"] = first["data"]["meta"]["next_cursor"]
                        return http_get("/api/v1/articles?" + urlencode(query), headers=headers)

                    count = {
                        "updates_quiet": 0,
                        "updates_recent": 100,
                        "updates_catchup": 10_000,
                    }.get(name)
                    cached = name in {"articles_cached", "articles_conditional"}
                    result = measured_case(
                        name,
                        operation,
                        samples=args.samples,
                        warmup=args.warmup,
                        concurrency=concurrency,
                        expected_count=count,
                        cached=cached,
                        threshold_ms=20.0 if name.startswith("updates_") else 100.0,
                        diagnostic=lambda: operation(diagnostic=True),
                    )
                    report["runs"].append(result)
                    write_json(output / "report.json", report)
                    logger.info(
                        "benchmark_result",
                        extra={
                            "scenario": name,
                            "concurrency": concurrency,
                            "p95_ms": result["p95_ms"],
                            "target_passed": result["target_passed"],
                        },
                    )
            if expected:

                def save_search(result: dict[str, Any]) -> None:
                    report["search_runs"].append(result)
                    write_json(output / "report.json", report)
                    logger.info(
                        "search_benchmark_result",
                        extra={
                            "scenario": result["name"],
                            "p95_ms": result["p95_ms"],
                            "target_passed": result["target_passed"],
                        },
                    )

                run_matrix(app, args, expected, http_get, output, save_search)
        except Exception as exc:
            report["error_type"] = type(exc).__name__
            raise
        finally:
            process.terminate()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            report["finished_at"] = datetime.now(UTC).isoformat()
            report["phase4_targets_passed"] = len(report["runs"]) == 8 * len(
                args.concurrency
            ) and all(r["target_passed"] for r in report["runs"])
            report["search_targets_passed"] = (
                args.samples >= 300
                and args.warmup >= 20
                and set(args.concurrency) == {1, 4}
                and plans["fts_selective_gin_used"]
                and len(report["search_runs"]) == 22 * len(args.concurrency)
                and all(r["target_passed"] for r in report["search_runs"])
            )
            report["targets_passed"] = (
                args.suite == "phase5" or report["phase4_targets_passed"]
            ) and (args.suite == "phase4" or report["search_targets_passed"])
            write_json(output / "report.json", report)
            for source in profile_dir.glob("naijanews-bench-*.prof"):
                with (output / (source.stem + ".txt")).open(
                    "w", encoding="utf-8"
                ) as profile_output:
                    pstats.Stats(str(source), stream=profile_output).strip_dirs().sort_stats(
                        "cumulative"
                    ).print_stats(45)
    return report["targets_passed"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--disposable", action="store_true")
    parser.add_argument("--samples", type=int, default=300)
    parser.add_argument("--warmup", type=int, default=20)
    parser.add_argument("--concurrency", type=int, nargs="+", default=[1, 4])
    parser.add_argument("--output", required=True)
    parser.add_argument("--as-of")
    parser.add_argument("--suite", choices=("phase4", "phase5", "all"), default="phase4")
    args = parser.parse_args()
    if not 20 <= args.samples <= 1000 or not 1 <= args.warmup <= 100:
        parser.error("samples must be 20..1000 and warmup 1..100")
    if not args.concurrency or any(c not in {1, 4} for c in args.concurrency):
        parser.error("documented concurrency levels are 1 and 4")
    if len(args.concurrency) != len(set(args.concurrency)):
        parser.error("concurrency levels must be unique")
    raise SystemExit(0 if run(args) else 1)


if __name__ == "__main__":
    main()
