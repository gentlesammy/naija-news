"""Production Flask request paths with the real rate/cache policies in the lab."""

import cProfile
import json
import os
import time
from pathlib import Path

from flask import Response, g, has_request_context
from sqlalchemy import event

from app import create_app
from app.extensions import db

# Isolated test URLs and test signing key; enforcement is explicitly enabled.
app = create_app("testing", {"RATELIMIT_ENABLED": True})


@app.before_request
def count_sql() -> None:
    g.benchmark_sql = 0


@app.after_request
def sql_header(response: Response) -> Response:
    # Lab-only instrumentation: no extra endpoint, cache bypass, or production hook.
    response.headers["X-Benchmark-SQL-Statements"] = str(g.get("benchmark_sql", 0))
    return response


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
