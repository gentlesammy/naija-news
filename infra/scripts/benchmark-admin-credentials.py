"""Local Argon2 capacity probe; run in the Linux backend image, without services."""

from __future__ import annotations

import json
import math
import os
import platform
import resource
import secrets
import statistics
import time
from concurrent.futures import ThreadPoolExecutor

from app.core.credentials import hash_password, verify_password


def main() -> int:
    candidate = secrets.token_urlsafe(32)
    encoded = hash_password(candidate)
    samples = []
    baseline = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    for concurrency in (1, 2):
        for principal, digest in (("known", encoded), ("unknown", None)):
            for _ in range(3):
                verify_password(digest, candidate)

            def sample(_: int, selected: str | None = digest) -> float:
                start = time.perf_counter()
                verify_password(selected, candidate)
                return (time.perf_counter() - start) * 1000

            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                values = list(pool.map(sample, range(20)))
            samples.append(
                {
                    "concurrency": concurrency,
                    "principal": principal,
                    "samples_ms": values,
                    "p95_ms": sorted(values)[math.ceil(len(values) * 0.95) - 1],
                    "median_ms": statistics.median(values),
                }
            )
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    delta = peak - baseline / 1024
    passed = delta <= 128 and all(item["p95_ms"] <= 1000 for item in samples)
    print(
        json.dumps(
            {
                "samples": samples,
                "rss_delta_mib": delta,
                "rss_peak_mib": peak,
                "hardware": {
                    "platform": platform.platform(),
                    "cpu_count": os.cpu_count(),
                },
                "method": "20 samples plus 3 warmups per principal/concurrency; two-slot admission",
                "limits": {"p95_ms": 1000, "rss_delta_mib": 128},
                "passed": passed,
            },
            indent=2,
        )
    )
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
