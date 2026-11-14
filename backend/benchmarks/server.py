"""Production Flask request paths with the real rate/cache policies in the lab."""

import cProfile
import json
import os
import time
from pathlib import Path
from typing import Any

from flask import Response, g, has_request_context
from sqlalchemy import event

from app import create_app
from app.core import query_cache, snapshots
from app.extensions import db

# Isolated test URLs and test signing key; enforcement is explicitly enabled.
app = create_app("testing", {"RATELIMIT_ENABLED": True})


@app.before_request
def count_sql() -> None:
    g.benchmark_sql = 0
    g.benchmark_query_keys = []
    g.benchmark_query_hits = 0
    g.benchmark_query_puts = 0
    g.benchmark_captures = 0


@app.after_request
def sql_header(response: Response) -> Response:
    # Lab-only instrumentation: no extra endpoint, cache bypass, or production hook.
    response.headers["X-Benchmark-SQL-Statements"] = str(g.get("benchmark_sql", 0))
    response.headers["X-Benchmark-Query-Cache"] = (
        "hit" if g.benchmark_query_hits and not g.benchmark_query_puts else "miss"
    )
    response.headers["X-Benchmark-Query-Keys"] = json.dumps(g.benchmark_query_keys)
    response.headers["X-Benchmark-Snapshot-Captures"] = str(g.benchmark_captures)
    representation = g.get("public_representation")
    response.headers["X-Benchmark-Snapshots"] = json.dumps(
        [s.id for s in representation.snapshots] if representation else []
    )
    return response


_query_call = query_cache._call
_snapshot_call = snapshots._call


def query_call(operation: str, key: str, *args: Any, **kwargs: Any) -> Any:
    value = _query_call(operation, key, *args, **kwargs)
    if has_request_context():
        g.benchmark_query_keys.append(key)
        g.benchmark_query_hits += int(operation == "get" and bool(value))
        g.benchmark_query_puts += int(operation == "put")
    return value


def snapshot_call(*args: str) -> Any:
    value = _snapshot_call(*args)
    if has_request_context() and args[0] == "put" and value:
        g.benchmark_captures += int(json.loads(value)["id"] == args[2])
    return value


# Instrument only this isolated WSGI application; no production hooks or bypasses.
query_cache._call = query_call
snapshots._call = snapshot_call


def observe_sql(*args: object) -> None:
    if has_request_context():
        g.benchmark_sql = g.get("benchmark_sql", 0) + 1


with app.app_context():
    event.listen(db.engine, "before_cursor_execute", observe_sql)


_wsgi = app.wsgi_app


def profile_diagnostic(environ, start_response):
    modes = {
        "/api/v1/articles": {
            "articles_cached",
            "articles_uncached",
            "articles_filtered_uncached",
            "articles_page_uncached",
            "articles_conditional",
        },
        "/api/v1/updates": {"updates_quiet", "updates_recent", "updates_catchup"},
        "/api/v1/search": {
            f"search_{name}_{mode}"
            for name in (
                "selective",
                "common",
                "phrase",
                "exclusion",
                "accent",
                "filtered",
                "no_match",
                "continuation",
            )
            for mode in ("cold", "warm")
        },
        "/api/v1/publishers": {
            f"publisher_{name}_{mode}"
            for name in ("prefix", "fuzzy", "no_match")
            for mode in ("cold", "warm")
        },
    }
    mode = environ.get("HTTP_X_BENCHMARK_PROFILE")
    if mode not in modes.get(environ.get("PATH_INFO"), set()):
        return _wsgi(environ, start_response)
    started, cpu_started = time.perf_counter(), time.process_time()
    profile = cProfile.Profile()
    profile.enable()
    try:
        return _wsgi(environ, start_response)
    finally:
        profile.disable()
        wall_ms = (time.perf_counter() - started) * 1000
        cpu_ms = (time.process_time() - cpu_started) * 1000
        path = (
            Path(os.environ["BENCHMARK_PROFILE_DIR"]) / f"naijanews-bench-{mode}-{os.getpid()}.prof"
        )
        profile.dump_stats(str(path))
        path.with_suffix(".json").write_text(
            json.dumps({"wall_ms": wall_ms, "cpu_ms": cpu_ms}) + "\n", encoding="utf-8"
        )


app.wsgi_app = profile_diagnostic
