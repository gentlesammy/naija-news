"""Deterministic search semantics and separately classified real HTTP samples."""

import itertools
import json
import logging
import math
import statistics
import time
from argparse import Namespace
from collections import Counter
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from flask import Flask

from app.core import query_cache, snapshots
from app.extensions import db, redis_client
from app.services import publisher_search, search
from benchmarks.fixture import ARTICLE_COUNT, article_row, require_disposable_database

logger = logging.getLogger(__name__)
Record = dict[str, Any]

SEARCH_CASES = {
    "selective": {"q": "selectivebench"},
    "common": {"q": "economybench"},
    "phrase": {"q": '"fuel subsidy"'},
    "exclusion": {"q": '"fuel subsidy" -petrol'},
    "accent": {"q": "Oyo"},
    "filtered": {"q": "economybench", "category": "bench-cat-02", "publisher": "bench-pub-04"},
    "no_match": {"q": "zznonexistentbench"},
    "continuation": {"q": "economybench"},
}


def query_variant(q: str, index: int) -> str:
    """Distinct canonical identities with the identical parsed positive query."""
    if not q.startswith('"'):
        q = '"' + q + '"'
    closing = q.index('"', 1)
    return '"' + " " * (index % 70) + q[1:closing] + " " * ((index // 70) % 70) + q[closing:]


def matches(name: str, index: int, row: Record) -> bool:
    """Independent fixture membership, without using a production SQL predicate."""
    if (
        row["visibility"] != "visible"
        or row["duplicate_of_id"] is not None
        or row["feed_id"] == 38
        or row["publisher_id"] == 20
    ):
        return False
    if name in {"common", "continuation"}:
        return index % 10 == 7
    if name == "filtered":
        story = row["story_cluster_id"]
        return (
            index % 10 == 7
            and row["publisher_id"] == 5
            and 3 in {story % 10 + 1, (story + 1) % 10 + 1}
        )
    return {
        "selective": index % 1000 == 7,
        "phrase": index % 20 == 7,
        "exclusion": index % 20 == 7 and index % 40 != 7,
        "accent": index % 100 == 17,
        "no_match": False,
    }[name]


def manifest(app: Flask, as_of: datetime) -> dict[str, Record]:
    independent = {name: set() for name in SEARCH_CASES}
    for index in range(1, ARTICLE_COUNT + 1):
        row = article_row(index, as_of)
        for name in SEARCH_CASES:
            if matches(name, index, row):
                independent[name].add(index)
    result = {}
    for name, query in SEARCH_CASES.items():
        logger.info("search_preflight", extra={"scenario": name})
        with app.app_context(), search.search_read() as reader:
            spec = reader.prepare(**query)
            ids = list(db.session.execute(search.ranked_query(spec)).scalars())
            if set(ids) != independent[name]:
                raise RuntimeError(f"Fixture membership differs from SQL for {name}")
        identities = set()
        for index in (0, 1, 69, 70, 4899):
            with app.app_context(), search.search_read() as reader:
                variant = reader.prepare(**{**query, "q": query_variant(query["q"], index)})
                if variant.tsquery != spec.tsquery:
                    raise RuntimeError("Cold variant changed the parsed search query")
                identities.add(variant.identity)
        if len(identities) != 5:
            raise RuntimeError("Cold variant identities are not distinct")
        result[name] = {
            "query": query,
            "eligible_matches": len(ids),
            "first_ids": ids[:20],
            "continuation_ids": ids[20:40],
        }
    return result


# Only the guarded, disposable lab's completed requests are cleaned. Keep limiter
# state, scope generations and all unrelated cache data. No FLUSHDB/keyspace scan.
_RELEASE = """
local meta=redis.call('HGET',KEYS[1],'m:'..ARGV[1])
if meta then
 local reuse=cjson.decode(meta).reuse
 if redis.call('HGET',KEYS[1],'i:'..reuse)==ARGV[1] then
  redis.call('HDEL',KEYS[1],'i:'..reuse)
 end
 redis.call('HDEL',KEYS[1],'d:'..ARGV[1],'m:'..ARGV[1])
end
"""


def release(app: Flask, responses: Sequence[Record]) -> None:
    require_disposable_database(str(app.config["SQLALCHEMY_DATABASE_URI"]), disposable=True)
    query_keys, snapshot_ids = set(), set()
    for response in responses:
        headers = response["headers"]
        query_keys.update(json.loads(headers.get("X-Benchmark-Query-Keys", "[]")))
        snapshot_ids.update(json.loads(headers.get("X-Benchmark-Snapshots", "[]")))
    with app.app_context():
        for key in query_keys:
            redis_client.client.hdel(query_cache.KEY, "d:" + key, "m:" + key)
        for key in snapshot_ids:
            redis_client.client.eval(_RELEASE, 1, snapshots.SNAPSHOT_KEY, key)


def coordinated_batch(
    pool: ThreadPoolExecutor,
    prepare: Callable[[int], Record],
    measure: Callable[[Record], Record],
    count: int,
) -> tuple[list[Record], list[Record]]:
    """Finish every setup before any timed request starts."""
    prepared = list(pool.map(prepare, range(count)))
    return prepared, list(pool.map(measure, prepared))


def run_matrix(
    app: Flask,
    args: Namespace,
    expected: dict[str, Record],
    http_get: Callable[..., Record],
    output: Path,
    on_result: Callable[[Record], None],
) -> list[Record]:
    results = []
    nonce = itertools.count()
    for concurrency in args.concurrency:
        for domain, names in (
            ("search", SEARCH_CASES),
            ("publisher", ("prefix", "fuzzy", "no_match")),
        ):
            for name in names:
                for mode in ("cold", "warm"):
                    label = f"{domain}_{name}_{mode}_c{concurrency}"
                    resources = []
                    publisher_expected = {}
                    if domain == "publisher":
                        for lane in range(1, concurrency + 1):
                            for q in (
                                f"Publisher {lane:02d}",
                                f"Publiser {lane:02d}",
                                f"zzabsent{lane}",
                            ):
                                with app.app_context():
                                    page = publisher_search.list_publisher_query(q=q)
                                    publisher_expected[q] = [p.id for p in page["data"]]
                    stable_variants = [next(nonce) for _ in range(concurrency)]

                    def prepare(
                        lane: int,
                        *,
                        domain: str = domain,
                        name: str = name,
                        mode: str = mode,
                        stable_variants: list[int] = stable_variants,
                        publisher_expected: dict[str, list[int]] = publisher_expected,
                    ) -> Record:
                        if domain == "search":
                            query = dict(SEARCH_CASES[name])
                            variant = next(nonce) if mode == "cold" else stable_variants[lane]
                            query["q"] = query_variant(query["q"], variant)
                            path = "/api/v1/search?"
                            wanted = expected[name][
                                "continuation_ids" if name == "continuation" else "first_ids"
                            ]
                        else:
                            q = {
                                "prefix": f"Publisher {lane + 1:02d}",
                                "fuzzy": f"Publiser {lane + 1:02d}",
                                "no_match": f"zzabsent{lane + 1}",
                            }[name]
                            query, path = {"q": q}, "/api/v1/publishers?"
                            wanted = publisher_expected[q]
                        setup = []
                        started = time.perf_counter()
                        if domain == "search" and name == "continuation":
                            first = http_get(path + urlencode(query))
                            setup.append(first)
                            if first["status"] == 200:
                                query["cursor"] = first["data"]["meta"]["next_cursor"]
                        if mode == "warm" and all(r["status"] == 200 for r in setup):
                            setup.append(http_get(path + urlencode(query)))
                        return {
                            "url": path + urlencode(query),
                            "wanted": wanted,
                            "setup": setup,
                            "setup_ms": (time.perf_counter() - started) * 1000,
                        }

                    def measure(prepared: Record) -> Record:
                        if any(r["status"] != 200 for r in prepared["setup"]):
                            return {
                                "status": prepared["setup"][-1]["status"],
                                "ms": 0,
                                "sql": 0,
                                "headers": {},
                                "data": None,
                            }
                        return http_get(prepared["url"])

                    def batch(
                        pool: ThreadPoolExecutor,
                        count: int,
                        *,
                        prepare: Callable[[int], Record] = prepare,
                        measure: Callable[[Record], Record] = measure,
                        resources: list[Record] = resources,
                        mode: str = mode,
                    ) -> list[Record]:
                        prepared, responses = coordinated_batch(pool, prepare, measure, count)
                        rows = []
                        for setup, response in zip(prepared, responses, strict=True):
                            headers = response["headers"]
                            ids = (
                                [r["id"] for r in response["data"]["data"]]
                                if response["status"] == 200
                                else []
                            )
                            rows.append(
                                {
                                    "ms": response["ms"],
                                    "sql": response["sql"],
                                    "status": response["status"],
                                    "ids": ids,
                                    "cache": headers.get("X-Benchmark-Query-Cache", "setup-failed"),
                                    "captures": int(
                                        headers.get("X-Benchmark-Snapshot-Captures", 0)
                                    ),
                                    "correct": response["status"] == 200
                                    and ids == setup["wanted"]
                                    and all(r["status"] == 200 for r in setup["setup"]),
                                    "setup_ms": setup["setup_ms"],
                                    "setup_requests": len(setup["setup"]),
                                }
                            )
                            resources.extend(
                                {"headers": r["headers"]} for r in [*setup["setup"], response]
                            )
                        if mode == "cold":
                            release(app, resources)
                            resources.clear()
                        return rows

                    warmup, raw = [], []
                    captures = int(mode == "cold" and name != "continuation")
                    sample_path = output / (label + ".json")
                    diagnostic = None
                    state: Record = {"diagnostic": diagnostic}

                    def save(
                        complete: bool,
                        *,
                        sample_path: Path = sample_path,
                        warmup: list[Record] = warmup,
                        raw: list[Record] = raw,
                        publisher_expected: dict[str, list[int]] = publisher_expected,
                        state: Record = state,
                    ) -> None:
                        sample_path.write_text(
                            json.dumps(
                                {
                                    "complete": complete,
                                    "warmup": warmup,
                                    "attempts": raw,
                                    "publisher_expected_ids": publisher_expected,
                                    "diagnostic": state["diagnostic"],
                                },
                                indent=2,
                            )
                            + "\n",
                            encoding="utf-8",
                        )

                    with ThreadPoolExecutor(max_workers=concurrency) as pool:
                        while len(warmup) < args.warmup:
                            warmup.extend(batch(pool, min(concurrency, args.warmup - len(warmup))))
                        # Profile a warmed request outside all timed samples.
                        prepared = prepare(0)
                        response = http_get(
                            prepared["url"],
                            headers={"X-Benchmark-Profile": f"{domain}_{name}_{mode}"},
                        )
                        diagnostic = {
                            "ms": response["ms"],
                            "status": response["status"],
                            "cache": response["headers"].get("X-Benchmark-Query-Cache"),
                            "captures": response["headers"].get("X-Benchmark-Snapshot-Captures"),
                        }
                        state["diagnostic"] = diagnostic
                        resources.extend(
                            {"headers": r["headers"]} for r in [*prepared["setup"], response]
                        )
                        if mode == "cold":
                            release(app, resources)
                            resources.clear()
                        save(False)
                        while True:
                            selected_count = sum(r["selected"] for r in raw)
                            if selected_count >= args.samples:
                                break
                            if len(raw) >= args.samples and (
                                len(raw) >= args.samples * 2 or any(not r["correct"] for r in raw)
                            ):
                                break
                            count = min(concurrency, args.samples - selected_count)
                            for row in batch(pool, count):
                                row["selected"] = (
                                    row["cache"] == ("hit" if mode == "warm" else "miss")
                                    and row["captures"] == captures
                                )
                                raw.append(row)
                            if len(raw) % 100 == 0:
                                save(False)
                    release(app, resources)
                    save(True)
                    selected = [r for r in raw if r["selected"]]
                    values = sorted(r["ms"] for r in selected)
                    p95 = values[max(0, math.ceil(len(values) * 0.95) - 1)] if values else None
                    result = {
                        "name": label,
                        "domain": domain,
                        "cache_mode": mode,
                        "concurrency": concurrency,
                        "samples": len(selected),
                        "attempts": len(raw),
                        "warmup": args.warmup,
                        "raw_samples": sample_path.name,
                        "p95_ms": p95,
                        "median_ms": statistics.median(values) if values else None,
                        "http_statuses": dict(Counter(str(r["status"]) for r in raw)),
                        "sql_statement_counts": dict(Counter(str(r["sql"]) for r in selected)),
                        "correctness_passed": all(r["correct"] for r in [*warmup, *raw]),
                        "threshold_ms": 150 if domain == "search" else None,
                        "measurement_complete": len(selected) >= args.samples,
                    }
                    result["target_passed"] = (
                        result["correctness_passed"]
                        and result["measurement_complete"]
                        and (domain != "search" or (p95 is not None and p95 < 150))
                    )
                    results.append(result)
                    on_result(result)
    return results
