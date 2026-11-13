# Stage 5.7 — Bounded query caching and conditional HTTP

Date: 2026-11-13. Starting commit: `dc89129`. The owner's Stage 5.7 request
authorizes this implementation while Phase 4 performance/sign-off and hosted CI
remain pending. No migration, dependency, environment variable or quota change
is added. Existing migration c510001 remains the database prerequisite.

## Consumer behavior

Search and publisher list query mode now support weak ETag/If-None-Match,
bodyless HEAD and bodyless 304 through the existing HTTP adapter. Keep the prior
body when receiving 304; Age, Expires and Cache-Control preserve the original
representation deadline. Requests still consume shared news 120/minute and
dedicated search/query 30/minute quotas before validation or cache lookup.

- Search freshness ends at the earliest of materialization+60 seconds, original
  snapshot expiry and the prepared five-second rank epoch's end. Crossing an
  epoch during work cannot advertise freshness into the following epoch.
- Publisher query freshness ends within materialization+60 seconds and original
  snapshot expiry. Repeated first-page hits retain the represented snapshot
  across navigation reuse frames, without renewing Age or expiry.
- Invalid/expired/evicted/mismatched continuation state still returns 400
  invalid_cursor and requires explicit restart. A warm response or conditional
  request cannot bypass this check.
- Cache hits retain bounded freshness; they do not requery every member. A miss
  rechecks live eligibility and query/filter/mode membership in bounded batches.
- Query bodies, rank policy and cursor v2 formats are unchanged. Unfiltered
  publisher discovery and other Phase 4 response-cache policies are unchanged.

## Owning transactions and race recovery

The public facades enable explicit RANKED_POLICIES in services/public_cache.py.
Internal navigation loaders default to uncached reads for navigation-only
callers/tests. Clients cannot select this internal flag through query arguments.
No cache wrapper begins a competing SQL transaction: navigation still owns clean
REPEATABLE READ/READ ONLY transactions and the same cumulative SearchBudget.
Pending/caller-owned writes are rejected before SQL, rollback or cache reuse.

Before lookup, the owning reader normalizes/folds input, resolves current filters
where applicable, observes database generation and verifies input cursor MAC,
bindings, original lifetime and ordinal boundary. Scope identity was observed
before that transaction began. Variant identity binds application namespace,
query/filter/rank/normalization/generation, limit, cursor digest, continuation
snapshot/mode where known and search rank epoch. Raw query text/credentials are
not used in Redis key names.

A first-page entry contains checksummed references to its original snapshot and
mode. Hits validate that snapshot and schema-allowlisted payload, result ordinals
and returned continuation. Missing/corrupt representations are rematerialized.
Atomic competing fills return the winning representation and its original
timestamps/references, rather than returning the losing local payload.

Scope identity is checked around lookup/fill. Drift escapes to navigation, which
retries the whole owning read at most twice under the same deadline. A fresh
final transaction checks database generation; final snapshot and scope checks
precede HTTP selection. Cache-hit/fill races cannot label an old repeatable-read
snapshot with a newly observed identity. A disappeared first-page snapshot
retries capture; a disappeared continuation returns 400 without silently restarting.

## Admission and failure policy

The model-free core/query_cache.py store owns only
`public:query_responses:v1`. Lua atomically admits at most 128 entries, 1 MiB per
encoded representation and 16 MiB of encoded payloads in total. Expiry fields and
payloads share one hash and eviction unit. Cleanup inspects at most 256 known
fields, without a keyspace scan or eviction of other responses. Corrupt-body
deletion compares the value observed by the reader. A duplicate fill keeps the
original body and deadline. An idle hash expires after two minutes; entry
deadlines remain at most 60 seconds and are cleaned on operations.

These byte limits count encoded JSON, including representation metadata, not
Redis allocator overhead. The exhaustive boundary recheck admitted 16,777,216
payload bytes and Redis reported 20,973,184 object bytes (about 20 MiB); the
128-small-entry measurement used 4,096 payload bytes and 8,264 Redis bytes.
MEMORY USAGE uses SAMPLES 0 over the bounded hash: default sampling can overestimate
mixed tiny expiry fields and large payloads. These are Redis-reported object
bytes, not total process RSS or global allocator fragmentation. The test checks
reported usage below 32 MiB for this workload and records final measurements
in the evidence artifact. Development data was never measured or
evicted. Existing snapshot admission remains 100k items/8 MiB each and shared
128 snapshots/64 MiB; the original Phase 4 response cache is not moved or resized.

| Dependency/failure | Result |
|---|---|
| Limiter unavailable | 503/Retry-After 5 before views, including warm/conditional reads |
| Query response store unavailable, full or oversized | Fresh materialization with no-store; no ETag/304 or renewed HTTP deadline |
| Required version/snapshot dependency unavailable | Existing first-page 503 or continuation 400 restart policy |
| Corrupt response payload | Schema/snapshot/boundary validation rejects it and loads a valid representation |
| Snapshot admission refusal or SQL budget exhaustion | 503/Retry-After 5; no truncated result or replacement live ranking |

## Writer dependency audit

No new version writer or invalidation path is introduced. Existing
core/cache.invalidate_after_commit still merges savepoints, discards rollback
and publishes only after the outer commit.

| Writer | Existing committed dependency | Query policy coverage |
|---|---|---|
| services/articles.py save and additive duplicate merge | cluster_scopes includes global and affected resources | Search includes global |
| services/retention.py pruning/repairs | affected cluster/global scopes | Search includes global |
| services/publishers.py source auto-disable | affected story/global scopes under existing assignment lock | Search includes global |
| services/metadata.py Publisher ORM/ORM-DML changes | publishers | Search and publisher query include publishers |
| Category/Tag metadata ORM/ORM-DML changes | categories/tags | Search includes both, including nested fields |
| Future manual Article/Feed/link or raw Core/SQL writers | Must register affected scopes through the existing helper and obey assignment/aggregate locking | No implicit raw-SQL publication is promised |

Publisher query depends only on publishers and database generation; unrelated
article writes do not invalidate it. Lost invalidation is tested deliberately:
an old conditional hit cannot extend the original deadline, and subsequent
materialization reads current data. Real HTTP requests use clean owning sessions;
an active caller's private writes cannot enter the response or snapshot store.

## Verification and remaining gates

The initial regression batch passed **166 tests in 150.43 seconds**, covering
existing navigation, query HTTP protection and Phase 4 response caching. The
new focused cache suite passed **52 tests in 57.91 seconds**, covering repeated
validators/Age, cursor validation, hit/fill and generation races, snapshot loss,
outage/admission fallback, commit/rollback/dependencies, unrelated writes, caller
writes, corruption, memory caps and fail-closed limiting. Full-suite results,
commands and source/contract/raw-artifact hashes are recorded in
[stage570-verification.json](evidence/phase5/stage570-verification.json).

The final full run passed **1104 tests, including 546 integration tests**, with
no skips/xfails, in **825.34 seconds**. All mandatory Phase 3 cases and 14 Phase 4
requirement groups pass. Ruff lint/format (208 files), strict mypy (103 application
files), all six import contracts and Bandit pass. Frontend lint/typecheck/format,
both Vitest tests and the production build pass. Gitleaks scanned all 26 commits
with no leaks. The frontend high-severity audit gate passes using the existing
container and read-only current package/lock files; its unchanged dependency set
retains one moderate minimatch advisory (GHSA-g3hv-75wg-m249). No dependency pins
or security defaults were changed.

OpenAPI and generated types regenerate byte-identically. This run's normal
requirements-resolving pip-audit command passes with no known vulnerabilities;
the Stage 5.6 rpds-py resolution failure was historical and no pin change was
needed. The earlier broader installed-image pip findings were not remediated or
reaudited here and remain a separate base-image follow-up. The frontend audit's
auxiliary JSON capture exits 1 for its moderate advisory, while the configured
high-severity gate exits 0. TLS verification remains enabled.

The first full run retained **1102 passes and two failures**: a sampled MEMORY
USAGE estimate exceeded the test's threshold, and an owning 500-article read
returned sanitized SearchUnavailable. Switching to SAMPLES 0 fixes the memory
measurement. The read failure did not reproduce in the targeted recheck; its
original underlying SQLSTATE was not retained, so no cause is claimed. Structured
error-class/SQLSTATE diagnostics now exclude SQL and query text, and the 2000 ms
budget is unchanged. Both cases pass the targeted recheck (24.50 seconds).
The initial failed JUnit and the recheck are retained alongside final evidence.

```powershell
./infra/scripts/test-backend.ps1 -PytestArgs @('--require-integration', '--phase3-evidence-dir=test-results/phase570-verified', '--junitxml=test-results/phase570-verified/all.xml', '-o', 'junit_family=xunit1', '-q', '--tb=short', '--show-capture=log')
docker compose run --rm --no-deps api sh -c "ruff check . && ruff format --check . && python -m mypy app && lint-imports && bandit -r app -q"
./infra/scripts/check-contracts.ps1
```

The standalone test runner uses uniquely named disposable tmpfs PostgreSQL/Redis
and cleans its containers/network. Development volumes/migrations/ingestion and
deployments are untouched. OpenAPI/frontend types document the added conditional
HTTP behavior. D18 remains inactive and refresh delivery disabled until Phase 7.

Stage 5.8 still consolidates mandatory Phase 5 acceptance; Stage 5.9 measures
isolated 100k performance. No p95 or hosted-CI acceptance is claimed. Existing
Phase 4 latency, hosted deferral, owner sign-off and previously documented
dependency audit follow-ups remain separate gates.
