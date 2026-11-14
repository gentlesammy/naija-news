"""Benchmark safety, deterministic data, and cache-state assertions are CI gates."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest

from benchmarks.fixture import article_row, require_disposable_database
from benchmarks.run import measured_case, percentile
from benchmarks.search_workload import SEARCH_CASES, coordinated_batch, query_variant, release

LAB = "postgresql+psycopg://naijanews_benchmark@postgres-benchmark/naijanews_benchmark"


@pytest.mark.parametrize(
    ("uri", "confirmed"),
    [
        (LAB, False),
        (LAB.replace("/naijanews_benchmark", "/naijanews"), True),
        (LAB.replace("@postgres-benchmark", "@localhost"), True),
        (LAB + "?host=elsewhere", True),
        (LAB.replace("postgresql+psycopg", "sqlite"), True),
    ],
)
def test_benchmark_refuses_non_lab_destinations(uri, confirmed):
    with pytest.raises(RuntimeError, match="disposable"):
        require_disposable_database(uri, disposable=confirmed)


def test_benchmark_accepts_only_the_explicit_lab():
    require_disposable_database(LAB, disposable=True)


def test_completed_request_cleanup_refuses_development_database(app):
    app.config["SQLALCHEMY_DATABASE_URI"] = LAB.replace("/naijanews_benchmark", "/naijanews")
    with pytest.raises(RuntimeError, match="disposable"):
        release(app, [])


def test_cold_query_variants_fit_input_and_identity_bounds():
    for query in SEARCH_CASES.values():
        variants = {query_variant(query["q"], i) for i in range(4900)}
        assert len(variants) == 4900
        assert all(2 <= len(q) <= 200 and q == q.strip() for q in variants)


def test_concurrent_timing_waits_for_all_setup_requests():
    prepared = []

    def prepare(index):
        prepared.append(index)
        return {"index": index}

    def measure(value):
        assert len(prepared) == 4
        return value

    with ThreadPoolExecutor(max_workers=4) as pool:
        setup, measured = coordinated_batch(pool, prepare, measure, 4)
    assert setup == measured == [{"index": i} for i in range(4)]


def test_synthetic_rows_are_deterministic_and_bounded():
    reference = datetime(2026, 11, 12, tzinfo=UTC)
    assert article_row(417, reference) == article_row(417, reference)
    for index in range(1, 101):
        row = article_row(index, reference)
        assert 1 <= row["publisher_id"] <= 20 and 1 <= row["feed_id"] <= 40
        assert row["published_at"] <= reference and row["story_cluster_id"] == (index - 1) // 5 + 1
        assert row["summary"] and len(row["summary"]) <= 1000
        assert row["url"].startswith("https://publisher-")


def test_p95_uses_nearest_rank():
    assert percentile(list(range(1, 101)), 0.95) == 95


def test_diagnostic_runs_after_warmup_and_outside_latency_samples():
    calls = []

    def operation():
        calls.append("request")
        return {"status": 200, "sql": 0, "ms": 1, "data": {}, "bytes": 1}

    result = measured_case(
        "articles_cached",
        operation,
        samples=20,
        warmup=2,
        concurrency=1,
        expected_count=None,
        cached=True,
        threshold_ms=100,
        diagnostic=lambda: calls.append("diagnostic"),
    )
    assert calls == ["request"] * 2 + ["diagnostic"] + ["request"] * 20
    assert result["samples"] == 20 and result["latencies_ms"] == [1] * 20


@pytest.mark.parametrize(("cached", "sql"), [(True, 1), (False, 0)])
def test_benchmark_cannot_mislabel_cached_and_uncached_results(cached, sql):
    response = {"status": 200, "sql": sql, "ms": 1, "data": {}, "bytes": 1}
    with pytest.raises(RuntimeError, match=r"warm response|uncached response"):
        measured_case(
            "articles",
            lambda: response,
            samples=20,
            warmup=1,
            concurrency=1,
            expected_count=None,
            cached=cached,
            threshold_ms=100,
        )
