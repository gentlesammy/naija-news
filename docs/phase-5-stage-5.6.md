# Stage 5.6 — Publisher autocomplete and fuzzy fallback

Date: 2026-11-13. Starting commit: `05d5049`. The owner's explicit Stage 5.6
request authorizes this implementation while Phase 4 performance/sign-off and
hosted CI remain pending. No migration, dependency or environment variable is added.

## HTTP and service contract

The existing `GET /api/v1/publishers` accepts optional `q`, alongside `limit` and
`cursor`. Omitting q preserves the original discovery order, response shape,
signed name_asc cursors, response cache and validators. Presence selects query
mode, including empty/repeated q; an empty query never falls back to discovery.
The thin route still makes one call to `services.publishers.list_public_publishers`.
That facade dispatches queries to `services/publisher_search.py` and keeps the
old no-query path unchanged. Publisher detail and tag autocomplete are unchanged.

```text
/api/v1/publishers
/api/v1/publishers?q=Punch
/api/v1/publishers?q=Oyo&limit=20
/api/v1/publishers?q=punchng
/api/v1/publishers?q=Punch&cursor=<opaque-token>&limit=100
```

Query mode uses the existing NFC/trim/control policy: 2–200 code points,
PostgreSQL-only accent folding, and at most 4096 folded UTF-8 bytes. It has no FTS
syntax interpretation. Percent, underscore and backslash are escaped for literal
prefix matching; punctuation-only names are legitimate publisher queries.
Missing q means discovery, while invalid present q returns 400
invalid_publisher_query. Structural unknown/repeated keys and invalid limits
remain 422, before query-text errors. Invalid, expired, evicted, cross-query,
cross-mode or policy/generation-mismatched cursors return 400 invalid_cursor and
require an explicit restart without cursor.

Success remains `{data: [{id, slug, name, website_url}, ...], meta:
{next_cursor, has_more}}`. Scores and internal mode are not exposed. No matches
are an empty 200. Publisher activation is the same public rule as discovery;
having no articles does not exclude an otherwise active publisher.

## Matching, ordering and bounds

All name/query comparisons use the exact Stage 5.1 indexed expression
`lower(public.search_fold_v1(value) COLLATE "C")`.

1. If any active literal prefix exists, return only active prefix matches.
   Exact normalized names come first, followed by normalized name ASC, slug ASC,
   id ASC. A fuzzy candidate cannot supplement a nonempty prefix set.
2. Otherwise, queries with at least three folded characters use pg_trgm full-name
   similarity strictly above 0.30. Two-character folded queries stay prefix-only.
   Use the indexable `OPERATOR(public.%)` predicate as well as the strict score
   test; no substring fallback or unrestricted similarity sort is added.
3. Fuzzy order is similarity rounded to six decimals DESC, normalized name ASC,
   slug ASC, id ASC. Inactive publishers never appear in either mode.

pg_trgm similarity is a `real`/float4 result. The strict comparison casts 0.30 to
REAL too, excluding an exact 0.30 score instead of admitting it through float4
promotion to float8. A real PostgreSQL boundary fixture verifies this. Fuzzy
punctuation behavior follows PostgreSQL's trigram extraction; literal wildcard
escaping applies to prefix matching.

Clean owning reads reuse `search_read`, SearchReader and the cumulative 2000 ms
SearchBudget. Reads are REPEATABLE READ/READ ONLY, with remaining statement_timeout
and streaming fetch deadlines. The 0.30 pg_trgm threshold is set transaction-locally
inside the owning read and rolled back afterward, preserving previous connection
settings. Caller-owned transactions/pending writes are rejected with 503 before
SQL, autoflush, rollback or shared snapshot publication.

Capture streams at most 100,001 IDs to detect the existing 100,000-item cap, and
retains the shared 8 MiB/snapshot, 128-snapshot and 64 MiB aggregate limits.
Admission/first-page store/budget failures return 503/Retry-After 5. No partial
candidate set is published as a complete result.

## Stable navigation and cache isolation

The original generic snapshot/cursor formats are unchanged. Query snapshots
store `(mode, id)` positions; all rows must have the same prefix/fuzzy mode.
An empty result needs no continuation mode. Signed v2 ordinal cursors bind
v1.publishers.query, folded query digest, search_fold_v1, publisher_name_v1 and
database generation. Changing limit is allowed. Original expiry is 60 seconds
from capture, never renewed by reads.

Materialization rechecks current activation and membership in the frozen mode in
at most 100-ID batches, refilling through removed/nonmatching candidates with
limit+1 lookahead. The cursor ends at the last returned survivor. Names may change
without moving an eligible survivor; new arrivals are excluded. A new exact
prefix cannot switch an existing fuzzy traversal to prefix mode. Fresh requests
observe the new prefix selection.

Publisher version identity is observed before the database transaction starts
and verified around capture/reuse/materialization. Drift restarts the whole owning
transaction at most twice, retaining the same budget. A fresh final read checks
database generation even without Redis publication. Unreadable continuations
return 400 restart errors; limiter outages keep their higher-priority 503 policy.

Query mode bypasses the existing v1.publishers.list response-cache policy. That
policy now rejects q arguments explicitly, preventing accidental query/cursor
reuse under its old binding. The existing HTTP hook makes query successes and
problems no-store; If-None-Match still returns a full 200 and HEAD is bodyless.
Unfiltered requests retain ETags/304 and their original cache identities.

Stage 5.7 must add a distinct query cache/admission policy with query/policy/
generation/mode/snapshot identity and original freshness deadlines. It must
validate navigation before cache hits/304 and preserve the bounded search-only
response admission from ADR 0010. Do not nest an owning query read inside an
already active generic cache transaction or reuse unfiltered validators.

## Protection

Presence of q on the exact `/api/v1/publishers` list path joins search's existing
30/minute Redis ApplicationLimit scope, in addition to shared news 120/minute.
Empty/repeated q, invalid arguments, HEAD and conditional reads count before
validation, across app instances. Omitted q and publisher detail retain only the
shared news policy. No second limiter or fallback is introduced. OPTIONS/probes/
docs remain exempt; socket identity ignores forwarding headers and normalizes
IPv4-mapped IPv6. Quota rejection is 429 with numeric Retry-After; limiter failure
is 503/Retry-After 5. Existing exact public CORS remains unchanged and excludes
admin/unknown namespaces and write methods.

## Verification and operations

The initial focused run passed **117 tests in 53.35 seconds** against disposable
PostgreSQL/Redis, before nine further race/budget/navigation cases were added.
The full run includes those cases and retains the mandatory Phase 3/4 gates.
It passed **1052 tests, including 494 integration tests**, with no skips/xfails,
in **874.68 seconds**. All 41 publisher service and 24 publisher HTTP cases pass,
alongside the retained Phase 3 cases and all 14 Phase 4 requirement groups. Five
new schema cases preserve omitted/present-q validation and precedence. The 54
existing warnings concern the migration get_engine deprecation. Ruff lint/format
passes on 205 files, strict mypy on 102 application files, all six import
contracts and Bandit pass.

Frontend lint/typecheck/format, both Vitest tests and the production build pass.
OpenAPI and frontend types regenerate byte-identically. Gitleaks scanned all 25
commits (about 3.77 MB) with no leaks. The frontend high-severity audit gate passes
in the existing frontend container with a read-only mount of the current package/
lock files and normal TLS validation. This avoids the host certificate limitation
recorded in Stage 5.5. Its unchanged dependency set still has one moderate
minimatch 10.2.6 advisory, GHSA-g3hv-75wg-m249, and no high/critical findings.

**Backend dependency audit limitation:** The normal requirements-resolving
pip-audit command failed because the package index could not resolve the existing
rpds-py==2026.9.1 pin. No dependency pins were changed. A metadata check verifies
all 42 declared pins match the installed image. A broader installed-package audit
(`pip-audit --local`) completes with findings: 12 advisory entries (six unique
IDs) for pre-existing base-image pip 25.0.1, and no findings for other installed
packages. The local application package is not on PyPI and is skipped by that
audit; its source is covered by the application checks. Both audit exit codes
are 1, and neither is claimed as a passing backend audit. Package-index
resolution and the base-image pip findings remain follow-up gates; backend
dependency/security acceptance is pending despite the passing application suite.
Raw installed-version and audit results are linked by hash below.

Exact final results, commands, source/contract hashes and raw-artifact references
are recorded in [stage560-verification.json](evidence/phase5/stage560-verification.json).

```powershell
./infra/scripts/test-backend.ps1 -PytestArgs @('--require-integration', '--phase3-evidence-dir=test-results/phase560-final', '--junitxml=test-results/phase560-final/all.xml', '-o', 'junit_family=xunit1', '-q', '--tb=short', '--show-capture=no')
docker compose run --rm --no-deps api sh -c "ruff check . && ruff format --check . && python -m mypy app && lint-imports && bandit -r app -q"
./infra/scripts/check-contracts.ps1
```

The standalone runner uses a unique test project, tmpfs services and existing
migrations through c510001; it never uses development volumes. No development
database migration, ingestion, publisher activation or deployment is performed.
Apply existing c510001 after c410001 before using query mode on another database;
see [Stage 5.1 operations](phase-5-stage-5.1.md). D18 remains inactive and refresh
delivery remains disabled until Phase 7.

OpenAPI and generated frontend types include optional publisher q. The frontend
remains a health shell. Search/query response caching is Stage 5.7, consolidated
mandatory acceptance Stage 5.8 and isolated 100k performance Stage 5.9. No new
index-use or p95 acceptance claim is made here. Existing Phase 4 latency failures,
deferred hosted CI and owner phase sign-off remain open.
