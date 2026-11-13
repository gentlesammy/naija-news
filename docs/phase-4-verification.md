# Stages 4.10–4.11 verification

Date: 2026-11-13. Baseline: `844afad`. This report covers local acceptance
implementation; [the handoff](phase-4-handoff.md) defines the consumer and
operations contract. Hosted CI is deferred by the owner and no Git remote is
configured. There is no hosted run link or owner phase sign-off. Phase 5 has not
started. [ADR 0009](adr/0009-public-api-acceptance-and-isolated-benchmarks.md)
records the design and migration decision.

## Correctness and contract gates

`tests/phase4_requirements.py` maps stable requirements to concrete integration
node IDs, including protocol and isolation variants. `--require-integration`
keeps every Phase 3 gate, requires the Phase 4 cases and both service URLs, and
turns integration skips/xfails into failures. The JSON report records selected
cases and setup/call/teardown outcomes. Missing variants cannot produce a green
requirement. CI publishes it with JUnit, unchanged quality evidence and the
independent-process refresh proof as `phase-4-acceptance`.

Actual HTTP responses from disposable PostgreSQL/Redis are validated against
the committed OpenAPI 3.0 document: all twelve news/polling/health operations,
all nine news HEAD/304 variants, polling and both health HEAD variants, six
validation/not-found problems, both dependency readiness failures and real
limiter 429/503 problems. Successful readiness validation uses the real disposable
PostgreSQL and Redis services. Validation supports OpenAPI nullable and internal refs,
checks formats, and disallows remote retrieval. A deliberately wrong schema
fails the validator unit test. A cold article HTTP request issues exactly five
read statements for limits 1 and 100, avoiding per-row query growth.

The snapshot regression failed before the fix: both REPEATABLE READ ordering
races and the active-writer snapshot leak. READ COMMITTED and REPEATABLE READ
now test independent rename/insert commits between the ordering query and
version verification. The outer response materializer restarts its owning
transaction; caller writes are neither rolled back nor admitted into snapshots.
Integration HTTP fixtures isolate request sessions from the fixture writer.
Migration coverage verifies index downgrade/upgrade preserves manual assignments;
the existing complete migration/metadata comparison remains mandatory.

| Acceptance requirement | Deterministic evidence |
|---|---|
| Public fields and nested eligibility | `public-disclosure` registry group; projection and endpoint leak tests |
| 500-row traversal with concurrent/backdated arrivals | `chronological-traversal`; real independent transactions |
| Five-outlet ranking and stable membership changes | `rank-and-live-coverage`; frozen-time ranking and coverage cursor tests |
| Relevant commit/rollback and unrelated validators | `committed-cache-and-rollback`; real save-to-HTTP tests |
| Hard age bound, reset/outage and navigation checks | `bounded-freshness-and-navigation`; original-age and repeated-304 cases |
| No snapshot poisoning across SQL isolation levels | `snapshot-transaction-isolation`; all four writer/isolation variants |
| Accurate first-public count and commit order | `accurate-updates`; PostgreSQL observation and arrival races |
| 400 cursors; maximum 100; strict queries | `runtime-openapi-problems` and chronological endpoint tests |
| Shared 429/Retry-After and fail-closed recovery | `shared-rate-policy`; multiple apps/workers and real Redis |
| Explicit public CORS and secure conditional reads | `cors-and-conditional-security`; full rate-limit API matrix remains in suite |
| Constant query counts and one-statement polling | `bounded-query-counts`; HTTP limits 1/100 and read-only SQL observers |
| Runtime schema/HEAD/304 agreement | `runtime-openapi-success`, `runtime-openapi-protocol`, `runtime-openapi-problems` |
| Migration rollback compatibility | `filter-index-migration`; full migration round trip and metadata comparison |
| Existing ingestion behavior | Preserved mandatory Phase 3 modules, both assignment races, quality holdout and cross-process dispatch |
| Article/polling p95 | Separate real HTTP benchmark below; correctness gates do not establish timing |
| Generated artifact drift | Explicit regeneration comparison plus fresh/repeated factory export tests |

The machine-readable report lists the concrete case IDs for each group. Full
suite success is required in addition to individual requirement statuses.

## Reproduce locally

From the repository root, with Docker Compose and the backend dev image:

```powershell
docker compose build api
./infra/scripts/test-backend.ps1 -PytestArgs @('--require-integration', '--phase3-evidence-dir=test-results/phase410-final', '--junitxml=test-results/phase410-final/all.xml', '-o', 'junit_family=xunit1', '-q', '--tb=short', '--show-capture=no')
./infra/scripts/check-contracts.ps1
# Run alone, after tests/builds finish. Output directories must be fresh.
./infra/scripts/benchmark-backend.ps1 -Samples 300 -Warmup 20 -Concurrency @(1, 4) -PauseDevelopment
```

Linux/macOS equivalents are `bash infra/scripts/test-backend.sh`,
`bash infra/scripts/check-contracts.sh` and
`bash infra/scripts/benchmark-backend.sh --samples 300 --warmup 20 --concurrency 1 4 --pause-development`.
Full runners default to mandatory integration. Explicit selections must include
`--require-integration` for acceptance. Never combine the standalone test or
benchmark Compose file with the development stack. The benchmark refuses a
wrong database identity, missing disposable acknowledgement or existing data.

Regular CI enforces correctness, query counts, migration round trips and contract
drift. The manually dispatched `public-api-performance.yml` workflow builds the
same image, runs the lab and uploads artifacts even on failure; timings must be
assessed on a controlled runner. `make ci` now includes contract regeneration
comparison; timing remains an explicit `make benchmark-backend` step.

## Performance method

The deterministic seed 410 loader creates 100,000 articles, 20 publishers,
40 feeds, ten categories, 100 tags and 20,000 stories over seven publication
days. Each article has two category links and approximately three tag links.
The fixture includes visible/held/hidden rows, duplicates, an inactive publisher,
an inactive feed and four inactive tags. The manifest records exact counts and
reference time. COPY, aggregate repair and public-arrival allocation commit once;
VACUUM/ANALYZE completes before read sampling. No existing database is truncated.

Gunicorn runs three synchronous worker processes. The API and load driver share
2 CPUs/2 GiB; PostgreSQL has 1.5 CPUs/2 GiB; Redis has 0.5 CPU/256 MiB. The Docker
VM reports four logical CPUs and 8,267,550,720 bytes memory on an Intel
i7-7600U/WSL2 host. Controlled measurements pause the six existing development
services and restore them afterward; no development volumes are changed.
One-off Compose checks/export jobs are excluded from this pause. Reports capture actual limits, versions and
running-container count. This is HTTP/1.1 on Linux loopback through the real WSGI
stack, with DB/Redis across an isolated bridge; TLS/proxy/CDN are outside scope.
The server uses testing credentials and WARNING-level request logging, with the
normal public cache and distributed rate policies enabled. This does not measure
the cost of production INFO-level access logging.

The client times connection/send through full body receipt; JSON decoding and
status/count/cache assertions run outside the interval. OpenAPI schema validation
is performed by the separate acceptance suite. Each scenario has warm-up followed by recorded raw samples;
p95 uses nearest rank. Concurrency 1 and 4 are separate results. Rate limits stay
enabled, using 250 bound loopback source peers within their real budgets. No
trusted-forwarding shortcut or rate exemption is installed. Warm cases must have
zero application SQL statements and cold/polling cases must have statements, or
the harness fails. Counts use SQLAlchemy's cursor events; driver pool pings and
transaction commands are excluded from the count but included in HTTP latency. Cold requests
use unique legitimate filters/cursors. For continuation, the preceding page is
obtained outside the measured next-page interval. Each request returns 20 rows
where available. Polling scenarios count 0, 100 and 10,000 surviving arrivals.
Profiling requests run after each scenario's warm-up and are excluded from
samples. Each warmed profile records wall and process CPU time separately;
query plans include both 100-arrival and 10,000-arrival polling.

`fixture.json`, `report.json` (including raw samples), `query-plans.json`, safe
hardware metadata, Gunicorn log and diagnostic profiles are written under ignored
`backend/test-results/phase4-*`. The process exits nonzero for incomplete runs or
any p95 target failure. The evidence records measured results, including failed
targets; these must not be inferred from correctness tests.

The first diagnostic pilot overlapped a Docker image rebuild and integration
tests; it missed every target (article p95 223–666 ms, polling 60–428 ms). It is
retained locally as `phase4-pilot`, not presented as controlled acceptance.
Its plans motivated reverse association indexes and removing the update
self-join. No benchmark failure is silently converted to a pass.

## Verification results

Local verification on 2026-11-13 used the existing dev image and the current
working tree above `844afad`. No remote is configured, so there is no PR or hosted
run link for this batch. All 14 deterministic requirement groups passed; their
concrete cases and outcomes are retained in
[acceptance.json](evidence/phase4/acceptance.json).

| Check | Actual result |
|---|---|
| Full mandatory backend suite | **784 passed**, including **315 integration**; no skips/xfails; 461.96 seconds |
| PostgreSQL migration round trips | Passed, including c410001 index removal/recreation with manual assignments preserved |
| Ruff lint and format | Passed; 189 Python files already formatted |
| Strict mypy | Passed on 95 application files |
| Import boundaries | All six contracts kept |
| Bandit | Passed |
| Backend dependency audit | No known vulnerabilities in pinned runtime/development requirements |
| Frontend | Locked install, ESLint, strict TypeScript, Prettier, two tests and production build passed |
| Frontend high-severity audit | Passed; one existing moderate advisory remains |
| OpenAPI and generated TypeScript | Both regenerate identically; cold/repeated factory checks also passed in the backend suite |
| Gitleaks history scan | Pinned CI image, network disabled; 18 commits scanned, no leaks |
| Runner syntax | Bash syntax and PowerShell parser checks passed |
| Hosted CI / owner sign-off | Pending, explicitly owner-deferred; Phase 5 has not started |

Full local JUnit and quality/dispatch artifacts are under
`backend/test-results/phase411-optimized/`. The 40 warnings are from the existing
Flask-Migrate `get_engine()` deprecation in migration round-trip tests. They are
not skipped tests. The first full verification also passed 777 cases before the
five additional HEAD/readiness variants were made mandatory. A subsequent
782-case run passed before the schema-lifetime and warmed-diagnostic regression
tests were added. Final verification includes both of those regressions and the
application/thread-scoped schema reuse optimization.

The initial frontend audit attempt failed certificate verification. The retry
used `NODE_EXTRA_CA_CERTS` pointing to a temporary PEM export of the Windows
trusted certificate stores; TLS verification remained enabled. No certificate
bundle, credential or machine setting is committed.

Measured performance is recorded separately below. A passing correctness table
does not waive the article/polling latency requirements. Hosted CI and owner
sign-off remain pending regardless of local results.

## Final measured performance and remaining acceptance

The final run, `phase4-optimized-20261113`, finished on 2026-11-13 at 11:08 UTC.
It loaded 100,000 articles, including 87,500 publicly eligible rows, and recorded
4,800 HTTP latency samples: 300 per scenario/concurrency pair, each following
20 warm-up requests. All response status/count/cache assertions passed. The
benchmark exited **1** because latency targets failed; the retained
[performance.json](evidence/phase4/performance.json) has `targets_passed=false`.
No timing failure has been waived.

| Scenario | p95 ms, concurrency 1 | p95 ms, concurrency 4 | Required p95 ms |
|---|---:|---:|---:|
| Articles, warm cache | 42.31 | 141.27 | <100 |
| Articles, cold first page | 109.67 | 302.22 | <100 |
| Articles, cold category + tag | 169.90 | 501.77 | <100 |
| Articles, cold continuation | 142.96 | 385.49 | <100 |
| Articles, conditional | 65.87 | 142.76 | <100 |
| Updates, zero arrivals | 23.82 | 63.20 | <20 |
| Updates, 100 arrivals | 30.67 | 65.56 | <20 |
| Updates, 10,000 arrivals | 53.34 | 122.47 | <20 |

Warm and conditional article samples performed zero application SQL statements;
cold first pages performed five, filtered pages seven, and continuation pages
six. Every polling response performed one statement and returned the expected
count. Cache/rate policies remained enabled throughout.

[Query plans](evidence/phase4/query-plans.json) retain actual SQL, bound parameters,
buffer usage and execution times. The final first-page ordering query took
0.432 ms; combined-filter ordering took 8.773 ms. Count plans took 0.529 ms for
100 arrivals and 10.074 ms for 10,000 arrivals. The cold ranked snapshot over
20,000 stories took 1,372.4 ms; it has no separate latency acceptance target in
this phase. These individual SQL timings do not establish HTTP p95.

Warmed diagnostic text and wall/CPU measurements are retained under
[profiles](evidence/phase4/profiles/), including the
[cache-hit profile](evidence/phase4/cache-hit-profile.txt). Profiles identified
Python serialization/validation costs as well as database/socket waits. Reusing
schemas per application/thread preserves validation and passed full acceptance,
but the measured results still do not meet performance acceptance. Further
work must address the measured HTTP costs and rerun the same controlled lab;
adding more indexes alone is not established as the solution by these plans.

The [prior 300-sample run](evidence/phase4/performance-before-schema-reuse.json)
and [2026-11-12 run](evidence/phase4/performance-20261112.json) retain their failures
for comparison. The focused 60-sample diagnostic run remains locally under
`backend/test-results/phase4-profile-20261113/`; it is not substituted for the
final 300-sample evidence. Original final logs, fixture manifest and binary
profiles remain under `backend/test-results/phase4-optimized-20261113/`.

[Host conditions](evidence/phase4/host-conditions.json) confirm that six
development services were paused and restored. All disposable benchmark/test
containers and networks were removed; development volumes were preserved.
The retained [development](evidence/phase4/clustering-development.json),
[holdout](evidence/phase4/clustering-holdout.json), and
[cross-process dispatch](evidence/phase4/cross-process-refresh.json) artifacts
preserve the mandatory Phase 3 evidence.

**Phase 4 acceptance remains pending:** performance targets are not met, hosted
CI is owner-deferred with no remote configured, and owner sign-off has not been
given. Stages 4.10–4.11 have local implementation and a reviewable handoff;
their acceptance completion criteria are not yet satisfied. Phase 5 has not
started, D18 remains inactive, and refresh delivery remains disabled.
