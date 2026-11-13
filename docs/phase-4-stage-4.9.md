# Stage 4.9: Distributed public rate limits and CORS

Date: 2026-11-12. Implements [ADR 0004 §7](adr/0004-public-read-consistency.md);
implementation details are in [ADR 0008](adr/0008-public-rate-limits-and-cors.md).

## Delivered behavior

News endpoints share a Redis fixed-window quota of 120 requests/minute per socket
IP across workers and factory apps. Invalid requests, HEAD, cache hits, and 304s
count. Probes, docs, and OPTIONS are exempt. Forwarding headers are ignored.
429 responses use problem+json, `rate_limited`, and numeric Retry-After. Limiter
storage failure returns no-store 503 with Retry-After 5, without memory fallback.

CORS is limited to public news and existing health paths, exact allowed origins,
and GET/HEAD/OPTIONS. Admin and unknown namespaces receive no CORS, including
errors and preflight. Conditional and error responses retain request IDs and
applicable CORS. Freshness headers, including Date and Age, are exposed.

The regression tests were run before the CORS fix: ten cases failed, including
admin error/preflight exposure and unsupported-method/exact-origin behavior.
New real-service cases cover shared apps/endpoints/methods, concurrent workers,
the default 120 limit, malformed routing, peer spoofing/normalization, real Redis
window expiry, warm-cache SQL exclusion, conditional requests, backend failure
during increment and Retry-After lookup, recovery, exemptions, and app ownership.
The required integration gate includes the new module and core security cases.
An additional regression failed before the routing fix: a malformed path ending
in `.static` received repeated 404s instead of spending its quota. A fixed
unmatched identifier closes the library's static exemption; encoded-newline paths
are also covered by the namespace matcher and regression cases.

## Verification

| Check | Result |
|---|---|
| Mandatory Python 3.12 / PostgreSQL 16 / Redis 7 suite | **726 passed**, including **273 integration tests**, no skips; **683.08 seconds** |
| New cases | 20 integration, 14 unit, and 10 API cases |
| Focused real-Redis limiter suite | **20 passed in 112.44 seconds** |
| Host unit/API suite | **453 passed** on Python 3.14 |
| Ruff lint / format | Passed; 177 Python files |
| Strict mypy | Passed on 95 application files |
| Import boundaries | All six contracts kept |
| Bandit / dependency consistency | Passed |
| Public contracts | OpenAPI/types regenerated; repeat generation is byte-identical |
| Frontend | Lint, strict types, formatting, both tests, and production build passed |
| Dependency audits | Backend: no known vulnerabilities; frontend high-severity gate passes, with one existing moderate advisory |
| Secret scans | Full Git history (17 commits) and tracked/untracked non-ignored files: no leaks |
| Backend dev image | Rebuilt with the pinned limiter dependency chain |

The prior 682-test checkpoint belongs to Stages 4.7-4.8. These checks measure
correctness, not the Stage 4.10 HTTP latency targets. Audits use the system trust
store/public CA bundle to handle this host's certificate chain; TLS verification
remains enabled. The mandatory runner writes JUnit and quality/process evidence
under ignored `backend/test-results/stage49/` using disposable services only.
The 34 container warnings are the existing Flask-Migrate get_engine deprecations.
JUnit confirms zero failures, errors, or skipped cases. The full run includes the
earlier cache contracts, migration round trips, both assignment races, unchanged
development/holdout quality gates, and the real cross-process refresh proof.

## Operations and limits

Rebuild with `docker compose build api`; runtime manifests pin Flask-Limiter 4.1.1,
limits 5.8.0, and their newly resolved dependency chain. No environment variable
or migration is added. Existing **c430001** remains required. The quota and outage
policy are security configuration in `app/config.py`, not operational dashboard
settings. Probes remain functional during limiter failure, while readiness still
reports its actual PostgreSQL/Redis dependency state.

The current direct-access stack uses socket peers. Deploying behind nginx without
the separately reviewed trusted-hop configuration will share the proxy's quota;
never trust arbitrary forwarded headers to avoid that deployment constraint.
The first request starts the minute-long fixed window; a boundary may admit a
burst permitted by that strategy. Redis counters are not a durable security ledger:
a Redis reset starts new budgets. No production volumes or business data are reset
by the tests.

The earlier Stage 4.7–4.8 review identified a repeatable-read snapshot-order retry
gap in `services/public_snapshots.py`. Stage 4.9 does not change that capture path
or claim to resolve it. Hosted CI remains deferred by the owner. Stage 4.10's
100k-row latency measurements and final phase acceptance remain outstanding.

```powershell
./infra/scripts/test-backend.ps1
./infra/scripts/test-backend.ps1 -PytestArgs @('tests/integration/test_public_rate_limits.py', '-q')
```

Historical checkpoint note: Stages 4.10–4.11 resolve the snapshot retry gap and
provide the next acceptance/performance evidence in
[the current verification report](phase-4-verification.md). The results above
remain the unchanged Stage 4.9 record.
