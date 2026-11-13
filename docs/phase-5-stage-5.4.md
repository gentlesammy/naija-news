# Stage 5.4 — Stable ranked search navigation

Date: 2026-11-13. Starting commit: `c4fd434`. The owner's explicit Stage 5.4
request authorizes this implementation while Phase 4 performance/sign-off and
hosted CI remain pending. No public search HTTP route is registered here.

## Service contract

`services.search.list_search(q=..., category=None, publisher=None, limit=20,
cursor=None)` returns `{data: tuple[ArticleView, ...], meta: {next_cursor,
has_more}}`, serializable by SearchListSchema. Relevance scores are not exposed.
The Stage 5.3 first-batch search_articles helper remains available. Navigation
lives in services/search_navigation.py behind the search domain facade.

First requests capture the complete matching, eligible article ID order at the
five-second ranking epoch. Later pages retain that order despite rank edits,
while rechecking current query/filter membership, active sources and public
eligibility through bounded projections. New arrivals/newly matching rows outside
the original ID list require a new traversal.

Existing signed cursor v2 and snapshot_order ordinals are reused unchanged.
Bindings include v1.search.list, SQL-folded query identity, optional category/
publisher slugs, normalization/rank versions and database generation. Snapshot
identity and original expiry are signed too. Limit is not a traversal binding,
so clients may change page size. Fold-equivalent queries can continue; distinct
query syntax does not silently share an identity. Phase 4 tokens are unchanged.

Schema syntax validation precedes SQL. Bounded SQL folding precedes signature/
binding verification, which precedes semantic query/filter-existence checks.
The FoldedQuery value lets the service authenticate navigation without folding
twice. It is trusted internal state and must match its prepared source arguments.

## Capture and transaction safety

1. Reject active caller transactions or pending ORM state before SQL/Redis work,
   preserving the caller's writes without autoflush, rollback or publication.
2. Observe four news scope versions before starting the owning database snapshot.
   Capture/reuse keys include binding/generation, scope identity and rank epoch.
3. Stream ordered IDs in batches of 500. Enforce existing 100,000-item / 8 MiB
   per-snapshot limits before admission. Redis retains its shared 128-snapshot /
   64 MiB aggregate limits; capacity failures never return partial search success.
4. Verify versions around capture/reuse and after materialization. Drift ends the
   owning transaction; retry at most twice from a fresh REPEATABLE READ snapshot.
   All three attempts share the original SearchBudget deadline.
5. End materialization, then check database generation in another fresh owning
   read. This detects generation changes even without Redis publication. Recheck
   scope identity before returning. An old-generation snapshot left after a failed
   attempt is unreachable under the new binding and expires under existing limits.

Pages scan candidates in chunks of at most 100. Deleted, ineligible or nonmatching
rows are skipped. Collect limit+1 surviving views; sign the last returned
survivor's ordinal so the lookahead item remains available on the next page.
Sparse scans use the same cumulative deadline rather than renewing per chunk.

The timeout listener now uses a separate **unnamed** control cursor. Executing
set_config on a named target cursor would consume its single execute. Before each
explicit FETCH, refresh_timeout applies the remaining statement timeout, followed
by monotonic deadline checks. Fetches/retries cannot renew the two-second budget.
Listeners/settings are restored on owning rollback. TCP/pool waits are not
forcibly interrupted, and this is not an HTTP p95 performance claim.

## Expiry and failures

Snapshots expire 60 seconds after initial capture. Reuse and page reads retain
that deadline; store wall-clock admission and final expiry checks remain active.

| Condition | Service result |
|---|---|
| Wrong signature, endpoint, query, filters or policy | 400 invalid_cursor |
| Expired/evicted/missing/corrupt continuation | 400 invalid_cursor; explicit restart |
| Database generation reset | Old continuation rejected; first-page race retries |
| Signed ordinal/lifetime differs from stored snapshot | 400 invalid_cursor |
| First-page admission or dependency failure | 503 service_unavailable / Retry-After 5 |
| Unreadable continuation/version protocol | 400 invalid_cursor; restart explicitly |
| Repeated drift or exhausted shared deadline | 503 service_unavailable / Retry-After 5 |
| Caller-owned transaction | 503; caller state preserved |
| No surviving members | Empty data, no cursor, has_more false |

Missing snapshots never silently restart at page one. Malformed version reply
types/shapes fail closed using the Redis dependency policy. Future Stage 5.5
limiter checks precede these errors; their fail-closed 503 policy takes precedence.

## Verification and handoff

The first test run failed because list_search did not exist. Initial navigation
passed 13 cases, including 500-row traversal. Strengthened navigation plus existing
search-service coverage passed 55 cases in 73.05s before the final two malformed
version-protocol parameter variants.

The final mandatory suite passed **928 tests (382 integration)**, with no skips
or xfails, exit 0 in **976.98 seconds**. All 14 Phase 4 requirement groups passed
and Phase 3 gates remain intact. The 54 existing migration get_engine()
deprecation warnings remain unchanged. All **32 new navigation cases** executed.
The disposable containers/network were cleaned up.

Ruff lint/format passed on 200 files, strict mypy on 100 application files,
and all six import contracts are kept. Bandit passed; OpenAPI and frontend types
regenerated **identically**. See [tracked verification](evidence/phase5/stage540-verification.json)
for commands, case names and source/artifact hashes. Raw JUnit, acceptance,
quality and cross-process evidence remains under ignored
`backend/test-results/phase540-final/`. Frontend builds/audits, dependency audits,
history scanning and performance were not rerun; prior results remain historical.

Coverage includes committed insert/delete/hide/reclassification/title/rank changes,
sparse refill/lookahead, changing limits, source deactivation, query canonicalization,
signed policy/ordinal/lifetime mismatches, corrupt/expired/evicted snapshots,
generation/capture/reuse races, bounded retries, aggregate admission and shared
deadlines during fetches/retries. All real-service checks use disposable standalone
PostgreSQL/Redis; development data/volumes remain untouched.

```powershell
./infra/scripts/test-backend.ps1 -PytestArgs @('tests/integration/test_search_navigation.py', 'tests/integration/test_search_service.py', '-q', '--tb=short', '--show-capture=no')
./infra/scripts/test-backend.ps1 -PytestArgs @('--require-integration', '--phase3-evidence-dir=test-results/phase540-final', '--junitxml=test-results/phase540-final/all.xml', '-o', 'junit_family=xunit1', '-q', '--tb=short', '--show-capture=no')
docker compose run --rm --no-deps api sh -c 'ruff check . && ruff format --check . && python -m mypy app && lint-imports'
docker compose run --rm --no-deps api bandit -r app -q
./infra/scripts/check-contracts.ps1
```

Stage 5.5 should expose the facade with SearchQuerySchema/SearchListSchema and
protection active from registration. Keep no-store until Stage 5.7: this stage
adds no response cache or HTTP validator policy. Stage 5.7 must adapt navigation
validation to these owning-read boundaries instead of nesting search_read in an
active generic cache transaction. observe_snapshot records the original deadline
for that future adapter.

No migration, dependency or environment variable is added. c510001 remains the
schema prerequisite. Hosted and 100k-row latency acceptance remain pending.
