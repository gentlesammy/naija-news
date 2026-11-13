# Stage 5.3 — PostgreSQL matching, filters and ranking

Date: 2026-11-13. Starting commit: `7f76bdf`. The owner explicitly requested
Stage 5.3 under the existing pending Phase 4 performance/sign-off and hosted-CI
gates. This stage implements services only; no public search route is registered.

## Service contract

`app.services.search.search_articles(q=..., category=None, publisher=None,
limit=20, reference_time=None)` returns an internal frozen SearchBatch:

- identity: digest of the SQL-folded query, shared with future navigation/cache.
- epoch: UTC evaluation time floored to five seconds.
- candidates: at most limit internal RankedCandidate values (ID, Decimal score,
  publication time), ordered in PostgreSQL.
- articles: bounded public ArticleView projections in the same order.
- has_more: whether the limit+1 candidate query found another result.

This is an internal first-batch primitive, **not a cursor-paginated HTTP response**.
Public relevance scores are not added to schemas. Stage 5.4 owns traversal and
continuations; Stage 5.5 owns protected HTTP exposure.

Input schemas are reused to preserve strict filter syntax and NFC query rules.
SQL calls public.search_fold_v1 with a bound value, checks folded size/identity,
and uses SQLAlchemy's PostgreSQL-registered websearch_to_tsquery with explicit
pg_catalog.simple configuration. numnode/querytree reject empty, negative-only
and unbounded OR queries before any article scan. A recognized query with no
matches returns an empty batch. There is no Python FTS parser or accent map.

Category and active publisher lookup follow the existing 404 conventions;
filters combine with AND through shared EXISTS-based public eligibility. Reads
reuse project_articles, excluding inactive nested tags and retaining null media.
No new approval, age or arrival-watermark predicate is introduced in this stage.

The SQL score uses ADR 0010's D/C/B/A weights 0.1/0.2/0.4/1.0, normalization 0,
six-hour half-life, age clamped at zero for future timestamps, and numeric rounding
to twelve places. Ties use published_at DESC then id DESC. To avoid floating-point
underflow for very old stored dates, the exponent is capped at 1000 half-lives;
all possible ranks for the bounded title/summary already round to zero there.
No new public age filter results from this numerical guard.

## Owning read and resource bounds

`search_read(budget=None)` owns a clean SQLAlchemy session transaction and yields
a SearchReader. Existing caller transactions or pending ORM state return sanitized
503 service_unavailable / Retry-After 5 before acquiring a connection, without
autoflush, commit or caller rollback. This includes caller-owned read transactions.

The owning transaction uses **REPEATABLE READ, READ ONLY**, set before its first
SELECT. Preparation, ordering and nested projection therefore see one coherent
database state. Successful/error paths roll back only this owning read. A later
call starts a fresh transaction and observes independent commits; this is not a
cross-request database snapshot. Database errors and connection-pool timeouts map
to sanitized SearchUnavailable without chained SQL/parameters in the response.

`SEARCH_SQL_BUDGET_MS` is an app configuration constant with default 2000,
validated as an integer from 1 through 2000. It is quality/security-gated, not a
new environment variable or operational dashboard setting. A SearchBudget carries
an absolute monotonic deadline and can be shared across future retry transactions.

Connection-local before/after cursor listeners enforce the remaining deadline
for every application SELECT, including the existing nested projection queries.
Before each query a directly parameterized psycopg SELECT set_config sets the
transaction-local statement_timeout; a direct DBAPI call avoids recursive events.
The listeners are removed before owning rollback, and local settings revert.
No database-wide setting or worker-global fallback changes. The transaction-mode
setup precedes these listeners because PostgreSQL forbids changing isolation
after the first SELECT. Deadline checks cover setup elapsed time, but this is
not an interruptible TCP/pool-acquisition deadline or an HTTP latency guarantee.

Candidate batches cap at 101 scalar rows; public projections cap at 100 IDs.
`ranked_query(spec)` exposes the reusable indexed-match/order SQL, capped at
100,001 rows for the later snapshot admission check. It does not sort rows in
Python or fetch all table data. Application SQL counts include transaction-mode
setup but exclude direct DBAPI timeout-control SELECTs; those controls still cost
round trips and are included in the monotonic budget.

## Stage 5.4 integration boundary

Use `with search_read(budget=shared_budget) as reader` for preparation, candidate
query execution and projections. SearchSpec is trusted internal data, not a
client-supplied object. Candidate/reader methods are not HTTP operations.

For snapshot capture, select ordered IDs from ranked_query rather than storing
Decimal scores/datetime objects in the existing primitive snapshot store. Enforce
its item/byte/admission limits and check the shared budget while streaming/filling
pages; server-side cursor fetches must not renew the cumulative budget. Restart
the entire owning transaction on identity drift, retaining the same budget.
Do not open search_read inside a materializer that has already started a caller
transaction. Future cache integration must preserve this ownership boundary.

## Verification

Tests first failed because the service module was absent. The initial executable
run caught a SQLAlchemy compiler issue: schema-qualified generic func objects
bypass the registered PostgreSQL full-text function. The service now uses the
registered websearch_to_tsquery construct, retaining bound text and explicit
simple configuration. Subsequent focused results and final evidence are recorded
below; no suppression or skip was introduced.

The final full mandatory run passed **896 tests (350 integration)**, with no
skips/xfails, exit 0 in **472.25 seconds**. All 14 Phase 4 requirement groups
passed and the Phase 3 mandatory gates remain intact. The same 54 existing
migration get_engine() deprecation warnings remain. Final focused runs passed
**25 integration cases** in 26.03s and **9 unit cases** in 5.76s.

Ruff lint/format passed on 198 files, strict mypy on 99 application files and
all six import contracts are kept. Bandit passed. OpenAPI and frontend types
regenerated **identically**. See [tracked verification](evidence/phase5/stage530-verification.json)
for commands, concrete new case names and source/artifact hashes. Raw JUnit,
acceptance, quality and cross-process evidence is retained in ignored
`backend/test-results/phase530-final/`. The runner cleaned up its disposable
containers and network. Frontend builds/audits, dependency audits and Git-history
scanning were not rerun; previous results remain historical.

Coverage includes title/summary weights, recency, future dates, deterministic
ties, very old dates, accents, phrases/exclusions, nonstemming simple behavior,
safe bound query text, unbounded/empty queries, filter conjunction, known empty
filters, public/nested eligibility, limits 1/100 with constant query counts,
pending/flushed caller writes, actual SQLSTATE 57014 cancellation, pool timeout
sanitization, settings/listener cleanup, shared deadlines and independent commits.

```powershell
./infra/scripts/test-backend.ps1 -PytestArgs @('tests/integration/test_search_service.py', '-q', '--tb=short', '--show-capture=no')
./infra/scripts/test-backend.ps1 -PytestArgs @('--require-integration', '--phase3-evidence-dir=test-results/phase530-final', '--junitxml=test-results/phase530-final/all.xml', '-o', 'junit_family=xunit1', '-q', '--tb=short', '--show-capture=no')
docker compose run --rm --no-deps api sh -c 'ruff check . && ruff format --check . && python -m mypy app && lint-imports'
docker compose run --rm --no-deps api bandit -r app -q
./infra/scripts/check-contracts.ps1
```

All real-service checks use the standalone disposable runner; development data
and volumes remain untouched. Migration c510001 remains the schema prerequisite;
this stage adds no migration, dependency or public schema. The API contract and
frontend generated types should regenerate identically. No 100k-row latency claim
is made before Stage 5.9, and Phase 4's failed targets remain open.

The ownership/timeout approach follows PostgreSQL 16's documented
[transaction-mode semantics](https://www.postgresql.org/docs/16/sql-set-transaction.html)
and [statement timeout controls](https://www.postgresql.org/docs/16/runtime-config-client.html).
The two-second cap, ranking formula and application error policy are project
decisions from ADR 0010, not PostgreSQL performance guarantees.
