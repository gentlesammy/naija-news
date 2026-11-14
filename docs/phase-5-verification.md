# Phase 5 verification — Stage 5.9

**Status:** Implementation and local backend correctness are delivered. Search
latency/resource acceptance is failing; formal phase completion remains pending.

The [Stage 5.10 consumer/operator handoff](phase-5-handoff.md) adds current usage,
rollout/recovery guidance and the acceptance ledger. The measurements and historical
source/artifact hashes below remain the Stage 5.9 evidence; no new runtime run is
claimed by the documentation stage.

Stage 5.9 extends the standalone benchmark with the workload agreed in
[ADR 0010](adr/0010-search-contracts.md). Correctness, latency, hosted CI and owner
sign-off have separate acceptance statuses. The evidence is based on commit
`18a3d07` plus the Stage 5.9 working-tree implementation.

<!-- stage590-results:start -->
## Search and autocomplete results

The coordinated run completed **44 cells** (32 search and 12 autocomplete),
with 13,268 attempted operations. 31/44 cells obtained the declared
cache-state sample count; 30/44 passed workload correctness. **6/32
search cells met all their sampling, correctness and p95 requirements.**
Performance acceptance is **failed**.

Each cell declares 300 samples and 20 warmups. Latencies below are cache-state-
classified timed responses, with request errors retained. A dagger marks a cell
with failed correctness or incomplete sampling; a latency value cannot make that
cell pass. Setup failures are recorded separately and never counted as timed
latency samples. The raw artifacts retain all cache/epoch misses and retries.

| Search scenario | Cold c1 p95 ms | Warm c1 | Cold c4 | Warm c4 |
|---|---:|---:|---:|---:|
| selective | 348.1 | 190.2 | 412.1 | 272.7 |
| common | 2037.6 † | 229.1 † | 4072.3 † | 253.5 † |
| phrase | 1780.7 † | 251.9 | 4089.3 † | 283.9 † |
| exclusion | 1387.3 † | 185.5 | 2995.1 † | 186.3 † |
| accent | 395.5 | 115.3 | 763.7 | 173.1 |
| filtered | 461.0 | 141.1 | 781.9 | 221.1 |
| no_match | 49.9 | 57.2 | 137.2 | 57.9 |
| continuation | 516.8 † | 400.6 † | 468.1 † | 335.2 † |

All search cells require p95 **below 150 ms**. Autocomplete has no architecture
latency target; its measured p95 values are reported separately.

| Autocomplete | Cold c1 p95 ms | Warm c1 | Cold c4 | Warm c4 |
|---|---:|---:|---:|---:|
| prefix | 91.1 | 43.4 | 130.5 | 93.7 |
| fuzzy | 90.0 | 70.8 | 145.2 | 132.0 |
| no_match | 74.1 | 44.4 | 131.1 | 80.2 |

Workload errors/incomplete cells:

| Cell | Attempts | Timed responses | Selected samples | Setup failures | HTTP statuses |
|---|---:|---:|---:|---:|---|
| search_common_cold_c1 | 300 | 300 | 232 | 0 | 200: 216, 500: 1, 503: 83 |
| search_common_warm_c1 | 300 | 299 | 291 | 1 | 200: 298, 503: 2 |
| search_phrase_cold_c1 | 300 | 300 | 293 | 0 | 200: 289, 503: 11 |
| search_exclusion_cold_c1 | 300 | 300 | 300 | 0 | 200: 296, 503: 4 |
| search_continuation_cold_c1 | 300 | 222 | 222 | 78 | 200: 222, 503: 78 |
| search_continuation_warm_c1 | 300 | 283 | 267 | 17 | 200: 283, 503: 17 |
| search_common_cold_c4 | 300 | 300 | 65 | 0 | 200: 59, 503: 241 |
| search_common_warm_c4 | 300 | 74 | 40 | 226 | 200: 63, 503: 237 |
| search_phrase_cold_c4 | 300 | 300 | 96 | 0 | 200: 63, 503: 237 |
| search_phrase_warm_c4 | 300 | 262 | 213 | 38 | 200: 232, 503: 68 |
| search_exclusion_cold_c4 | 300 | 300 | 243 | 0 | 200: 223, 503: 77 |
| search_exclusion_warm_c4 | 300 | 298 | 285 | 2 | 200: 295, 503: 5 |
| search_continuation_cold_c4 | 300 | 76 | 76 | 224 | 200: 76, 500: 3, 503: 221 |
| search_continuation_warm_c4 | 300 | 121 | 95 | 179 | 200: 121, 500: 1, 503: 178 |

[Final report](evidence/phase5/stage590/final/report.json),
[query manifest](evidence/phase5/stage590/final/search-manifest.json), and
[query plans](evidence/phase5/stage590/final/query-plans.json) retain exact values.
Raw sample files are archived under `final/samples/<raw_samples>.gz`; they are
standard gzip-compressed JSON. Profiles include readable summaries and compressed
cProfile data under `final/profiles/`. The [evidence manifest](evidence/phase5/stage590-verification.json)
records artifact/source hashes and individual measurement statuses.

### Hardware and process budgets

CPU: `Intel(R) Core(TM) i7-7600U CPU @ 2.80GHz`; 4 logical CPUs visible.
Docker host record: `4|8267546624|linux|x86_64|6.18.58.1-microsoft-standard-WSL2|29.1.2|0` (CPU count, memory bytes, OS, architecture,
kernel, Docker version, running-container count). Gunicorn uses three sync workers.

| Service | CPU limit | Memory limit |
|---|---:|---:|
| API and driver | 2 | 2 GiB |
| PostgreSQL | 1.5 | 2 GiB |
| Redis | 0.5 | 256 MiB |

The runner paused 6 development containers and restored
them afterwards. Its uniquely named disposable services were removed.

<!-- stage590-results:end -->

## Implementation and measurement method

The fixture retains seed 410, 100,000 articles, 20 publishers, 40 feeds, 20,000
stories, 10 categories and 100 tags. It adds deterministic title terms for selective
and common queries, a phrase, an exclusion, and an accented name. Independent Python
predicates check the complete eligible match set against PostgreSQL before timing.
The manifest records actual hit counts and the expected first/continuation IDs.

Eight search scenarios cover a selective term, common term, phrase, phrase with an
exclusion, accent folding, category plus publisher filters, no matches, and a common
query continuation. Each has cold and warm response-cache cells at concurrency 1
and 4. Autocomplete separately measures prefix, fuzzy and no-match queries, using
the fixture's 20 publishers. No autocomplete latency target is invented.

The runner uses real Gunicorn/HTTP requests with the production 120/minute news and
30/minute search quotas enabled. It binds requests to controlled loopback socket
peers from a 60,000-address pool; forwarding headers and limiter settings are not
used to bypass protection. Timings include connection establishment, queueing and
full-body receipt; client JSON validation happens afterwards.

Cold search variants insert whitespace inside quoted text. Preflight proves that
the canonical identities differ while PostgreSQL produces the identical `tsquery`.
First-page cold samples must actually capture a snapshot; continuation setup is
outside the measured request. Warm cells retain stable lane variants and prime them
before timed batches. All setup completes before a batch's timed requests start;
all measured requests finish before cleanup. Warm cache misses at epoch boundaries
remain in raw attempts, with additional requests used to obtain the declared hit
sample count. Failed requests are retained and fail correctness acceptance.

Concurrency is the number of simultaneously issued requests in a timed batch;
the next batch begins after the preceding batch and its cleanup finish. No
continuous-load throughput claim is made for these search measurements.

The lab counts actual query-cache hits and new snapshot captures. Query cache hits
still perform SQL for navigation/generation checks; they are not labelled by a
zero-SQL assumption. SQL counts are SQLAlchemy statement events and exclude DBAPI
timeout-control queries and server-side cursor FETCH operations. Diagnostic profiles
run after warmup and outside the timed sample set.

Cleanup removes only completed lab requests' response fields and snapshot metadata,
outside timing. Warm entries are retained within a cell. It preserves limiter
state, scope generations and unrelated data; there is no FLUSHDB or keyspace scan.
The cleanup helper refuses a development database URI. Standalone Compose uses
disposable PostgreSQL/Redis tmpfs services and never development volumes. The runner
pauses development containers for measurement and restores only those it paused.

Full acceptance requires at least 300 samples, at least 20 warmups, both concurrency
levels, every declared cell, correct results and observed selective FTS GIN use.
Every search cell must have HTTP p95 below 150 ms. A short diagnostic run cannot
claim full acceptance. Encoded cache and snapshot limits, SQL budgets and security
settings retain their application values.

## Query optimization and plans

The initial common-query plan materialized 87,500 eligible IDs and performed
87,500 article primary-key probes for 7,500 matching rows. Ranked search now adds
score/publication columns directly to the shared eligibility SELECT. It retains
the same visibility, feed/publisher consistency, filter, rank and ordering rules
with one Article relation in that ranking query.

Recorded common-query SQL execution was about 977 ms before this change and
458 ms in the next diagnostic plan. Those timings came from separate runs. The
selective query used `ix_articles_search_vector`; no planner setting forces an
index scan. Prefix/fuzzy publisher plans are also retained. A sequential scan on
the small publisher fixture is permissible.

## Correctness and checks

### Cancellation fix found after measurement

The measured matrix contains five HTTP 500 responses. Gunicorn traces show raw
psycopg `QueryCanceled` exceptions from timeout-control cursors, which bypassed
the SQLAlchemy-only error boundary. The service now catches raw driver errors at
that same owning-read boundary and maps them to the documented sanitized
503/Retry-After 5, with rollback and without increasing the budget.

Two new real-PostgreSQL HTTP regression cases trigger SQLSTATE 57014 for search
and publisher query mode. Both returned 500 before the fix. Both parameter variants
are now mandatory Phase 5 acceptance cases. The full 100k matrix above predates
this fix and has not been rerun afterwards; its failures remain unchanged in the
evidence. This error-mapping correction does not establish latency acceptance.

The complete mandatory Phase 3/4/5 backend run passed **1,111 tests**, including
548 integration cases, with no skips/xfails, failures or errors. Pytest reported
745.43 seconds and 54 existing Flask-Migrate `get_engine` deprecation warnings.
All 14 Phase 4 and seven Phase 5 requirement groups passed. The earlier
pre-measurement 1,108-test pass is retained separately from the final 1,111-test
post-fix run; both sets of artifacts are archived. The final coordinated
benchmark tooling then passed **14 safety/protocol tests**, including a check that
no timed concurrent request starts before all setup requests finish.

Ruff lint/format, strict mypy (103 app files), six import contracts and Bandit
passed. The frontend, API schemas and dependency manifests are unchanged; their
latest full checks are recorded in [Stage 5.8](phase-5-stage-5.8.md). Compressed
JUnit, acceptance, quality and cross-process evidence is retained with this report.

## Retained trials

- `trial-smoke`: an intentionally short 20-sample diagnostic run before the SQL
  join change. It exposed slow queries and was interrupted after useful failed
  evidence was saved; it is not acceptance evidence.
- `trial-negative-variants`: completed all 16 Phase 4 regression cells with 300
  samples and 20 warmups. Its cold search variants appended an absent exclusion;
  this preserved results but changed the parsed query and cost. Its search timings
  remain diagnostic and were replaced by equivalent-query measurements.
- `trial-grouped-preflight`: failed before timing because independent equivalence
  checks shared one request's SearchBudget. The harness now uses separate owning
  reads for those checks. No application SQL budget was increased.
- `trial-uncoordinated-warm`: preflight passed and completed cold cells, but its
  per-operation warm priming could overlap concurrent timed requests. It was
  replaced by coordinated setup/measurement batches. Saved timings remain diagnostic.

The preserved Phase 4 measurements and their historical comparisons are independent
of search acceptance. Existing Phase 4 failures remain open.

## Phase 4 regression comparison

The retained trial completed all 16 existing Phase 4 cells with 300 samples and
20 warmups. The prior reference is `performance-20261112.json`. Both runs use the
seed-410 100k dataset and the same declared container budgets; Phase 5 adds search
text/vector storage and the reference time differs. Percentages describe observed
run differences. Existing failed Phase 4 targets remain open independently.

| Scenario | Concurrency | Prior p95 ms | Current p95 ms | Change | Target ms | Passed |
|---|---:|---:|---:|---:|---:|---|
| articles_cached | 1 | 82.3 | 22.4 | -72.8% | 100 | yes |
| articles_uncached | 1 | 234.5 | 68.9 | -70.6% | 100 | yes |
| articles_filtered_uncached | 1 | 333.3 | 81.6 | -75.5% | 100 | yes |
| articles_page_uncached | 1 | 216.6 | 119.5 | -44.8% | 100 | no |
| articles_conditional | 1 | 99.4 | 53.9 | -45.8% | 100 | yes |
| updates_quiet | 1 | 45.0 | 25.1 | -44.2% | 20 | no |
| updates_recent | 1 | 53.9 | 41.1 | -23.6% | 20 | no |
| updates_catchup | 1 | 85.8 | 29.3 | -65.8% | 20 | no |
| articles_cached | 4 | 302.6 | 136.5 | -54.9% | 100 | no |
| articles_uncached | 4 | 418.8 | 211.9 | -49.4% | 100 | no |
| articles_filtered_uncached | 4 | 600.1 | 233.6 | -61.1% | 100 | no |
| articles_page_uncached | 4 | 547.6 | 190.4 | -65.2% | 100 | no |
| articles_conditional | 4 | 178.0 | 99.6 | -44.0% | 100 | yes |
| updates_quiet | 4 | 99.0 | 30.1 | -69.6% | 20 | no |
| updates_recent | 4 | 92.6 | 33.0 | -64.3% | 20 | no |
| updates_catchup | 4 | 194.2 | 84.7 | -56.4% | 20 | no |

The [comparison artifact](evidence/phase5/stage590/phase4-regressions.json) retains
the exact values and both environments.

## Reproduction

Run heavy tests, builds and benchmarks sequentially. The backend dev image already
contains the required pinned dependencies; there is no new image/dependency or
migration requirement for Stage 5.9.

```powershell
./infra/scripts/test-backend.ps1 -PytestArgs @('--require-integration', '--phase3-evidence-dir=test-results/phase590-postfix-tests', '--junitxml=test-results/phase590-postfix-tests/all.xml', '-o', 'junit_family=xunit1', '-q', '--tb=short', '--show-capture=log')
./infra/scripts/benchmark-backend.ps1 -Suite phase5 -Samples 300 -Warmup 20 -Concurrency @(1, 4) -PauseDevelopment -OutputName stage590-measured
# Repeat the Phase 4 regression scenarios as well:
./infra/scripts/benchmark-backend.ps1 -Suite all -Samples 300 -Warmup 20 -Concurrency @(1, 4) -PauseDevelopment
```

The Bash runner forwards the same Python arguments:
`bash infra/scripts/benchmark-backend.sh --suite phase5 --samples 300 --warmup 20 --concurrency 1 4 --pause-development`.
The measured runs in this report used the Windows PowerShell runner.
Choose a fresh `OutputName` for each invocation; the runner refuses existing
output directories and nonempty benchmark databases.

## Remaining gates

Hosted CI was **not run**: no remote is configured and the owner deferred hosted
setup. Owner sign-off and outstanding Phase 4 obligations remain pending. No
performance target, protection or acceptance requirement was waived.
