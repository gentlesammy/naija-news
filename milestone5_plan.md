# Milestone 5 — Phase 5 implementation plan

> **Status (2026-11-14):** Stages 5.0–5.9 are implemented locally; Stage 5.10 documentation is delivered for review in the [consumer/operator handoff](docs/phase-5-handoff.md). See [local correctness and failed benchmark evidence](docs/phase-5-verification.md) and [ADR 0010](docs/adr/0010-search-contracts.md); historical per-stage reports remain linked below. Migration c510001 follows c410001; apply it before updated ORM writers. Local correctness passed, but search performance acceptance failed; hosted CI is owner-deferred and owner sign-off is pending. Formal Phase 5 completion is not claimed. Phase 4 latency and sign-off obligations remain open: see [verification](docs/phase-4-verification.md), [handoff](docs/phase-4-handoff.md), and the [operator checklist](docs/phase-0-4-operator-checklist.md).
> **Scope:** Phase 5: Search in [architecture.md](architecture.md), especially §§5, 6, 9, 10, 10a, 13 and 15. Follow [AGENTS.md](AGENTS.md) and [README.md](README.md). This plan follows the structure of [milestone4_plan.md](milestone4_plan.md).
> **CI and GitHub:** Workflow definitions and local runners exist in this checkout, but a GitHub remote and hosted CI execution are not set up. Hosted checks remain explicitly deferred. Local results are not hosted acceptance, and this plan does not configure GitHub or authorize a push.

Each stage below has a goal, implementation steps, tests, dependencies and a completion gate. Numbers identify implementation work packages, not the seven ingestion stages. Write tests and regenerate contracts with each relevant change; the final acceptance stage consolidates evidence rather than introducing all testing at the end.

## What this phase delivers

- PostgreSQL full-text search over article titles and summaries, with title weighting, accent-insensitive matching, quoted phrases and exclusions.
- A public `GET /api/v1/search` endpoint with category/publisher filters and bounded ranked pagination, usable by Next.js and future mobile clients.
- Publisher-name autocomplete using `pg_trgm`, including an explicitly specified fuzzy fallback.
- Search-specific protection, cache/HTTP behavior, generated contracts, and repeatable correctness and 100k-article performance evidence.

Example acceptance: searching `Tinubu` ranks a title match above an otherwise comparable summary-only match; `Oyo` matches `Ọ̀yọ́`; `"fuel subsidy" -petrol` respects both the phrase and exclusion. Held, hidden, duplicate and inactive-source articles remain excluded through the existing public eligibility policy.

The news UI and search page remain Phase 7. Media/storage remains Phase 6; admin and production infrastructure remain later phases. Keep images null, D18 drafts inactive and revalidation delivery disabled under their existing deferrals. Search adds no separate search server or worker queue.

### Selected endpoint contracts

Stage 5.0 settled these additions in ADR 0010; the dependent stages implement them locally.

| Endpoint | Implemented behavior | Compatibility requirement |
|---|---|---|
| `GET /api/v1/search` | Required `q`, optional `category`, `publisher`, `cursor`, `limit`; article-shaped results with page metadata | New additive route; default limit 20, maximum 100 |
| `GET /api/v1/publishers?q=...` | Optional query enables name autocomplete with deterministic ranking and paging | Preserve existing response fields and the behavior/order of requests without `q` |
| Existing public routes | Keep current payloads, cursors, error statuses and quotas | Search changes must not alter Phase 4 contracts |

Do not add undocumented `tag`, offset, highlighting HTML, total counts or arbitrary sort modes. ADR 0010 scopes fuzzy fallback to publisher names; article search uses PostgreSQL full-text matching.

## Existing implementation to build on

The table preserves the planning observations and work allocation; current delivery
and acceptance statuses are recorded above and in each stage below.

| Existing foundation | Verified planning observation | Required work |
|---|---|---|
| `infra/postgres/init/01-extensions.sql` | Declares `pg_trgm` and `unaccent`; init scripts run only on fresh volumes | Migration must handle/check existing databases too |
| `models/articles.py` | Stage 5.1 adds stored `search_vector` and its GIN index; clustering index is preserved | Query the vector in Stage 5.3 |
| `models/publishers.py` | Stage 5.1 adds a normalized name trigram expression index | Use the identical indexed expression in Stage 5.6 |
| `services/public_eligibility.py`, `public_queries.py` | Shared eligibility, bounded public projections | Reuse for search results; preserve nested visibility and null media |
| `core/pagination.py`, `core/snapshots.py` | Signed, endpoint-bound cursors and bounded Redis snapshots | Extend for ranked search without breaking existing cursor formats |
| `services/public_reference.py`, `publishers.py` | Publisher discovery with stable navigation | Add an explicit query mode without changing unfiltered discovery |
| `services/public_cache.py`, `core/response_cache.py`, `core/http_cache.py` | Version identities, representation caching and HTTP freshness | Add search policy only after rank/pagination semantics are settled |
| `core/public_http.py`, `extensions.py`, `config.py` | Shared 120/minute news quota, dedicated 30/minute search scope and exact public CORS | Publisher query mode joins the dedicated scope in Stage 5.6 |
| `schemas/public.py`, `errors.py` | Strict keys, page limits and central problem responses | Preserve general 422 validation; deliberately implement search query 400 requirements |
| Test/benchmark runners and `.github/workflows/` | Local tooling and workflow definitions already exist | Extend local mandatory coverage; hosted execution remains deferred |

The existing article trigram index serves clustering; it is separate from the search full-text index and must not be repurposed or removed.

## Stage overview and dependencies

Stages **5.0–5.9 are implemented locally** and **5.10 documentation is delivered for review**. The owner's explicit stage requests authorize this work under the named pending gates. Local correctness passed; performance acceptance failed, hosted CI is deferred and owner sign-off remains pending. Local implementation readiness and formal phase acceptance remain separate.

| Stage | Deliverable | Depends on |
|---|---|---|
| 5.0 | Baseline, prerequisite status and reviewed search contracts | Phase 4 handoff; explicit disposition of pending gates |
| 5.1 | Generated search vector, indexes and reversible migration | 5.0 |
| 5.2 | Search schemas, normalization and query errors | 5.0 |
| 5.3 | Read-only matching, filters and ranking service | 5.1–5.2 |
| 5.4 | Stable ranked pagination and mutation handling | 5.3 |
| 5.5 | Search route, shared quota, dedicated limit, CORS and OpenAPI | 5.4 |
| 5.6 | Publisher autocomplete and fuzzy fallback | 5.1–5.2; reuse protection/contracts from 5.5 |
| 5.7 | Search response caching and conditional HTTP | 5.5–5.6 |
| 5.8 | Mandatory correctness and contract acceptance | 5.7 |
| 5.9 | Isolated 100k-article performance acceptance | 5.8 |
| 5.10 | Operations, consumer handoff and acceptance ledger | 5.8–5.9 evidence, including any failures |

## Stage 5.0 — Establish the baseline and settle search contracts

**Status:** Delivered locally. See [baseline and prerequisite disposition](docs/phase-5-stage-5.0.md) and [ADR 0010](docs/adr/0010-search-contracts.md). The decisions below are resolved there; Phase 4 acceptance and authorization for dependent implementation are not inferred from this stage.

**Goal:** Give implementation explicit behavior and preserve honest phase status.

**Primary files:** This plan, `docs/phase-5-stage-5.0.md`, and `docs/adr/0010-search-contracts.md`.

### Steps

1. Record the starting commit, migration head (`c410001` at planning time), current local test evidence and outstanding Phase 4 performance work. Run a fresh baseline when implementation starts; the recorded 784 passing tests are historical evidence until rerun.
2. Preserve architecture §15's sign-off requirement. Planning may proceed now. Before dependent implementation, record Phase 4 sign-off or an explicit owner decision allowing Phase 5 implementation while named Phase 4 gates remain open. The existing hosted-CI deferral does not silently waive failed latency targets or owner sign-off.
3. Record that no remote/hosted run is available. Use local branches, commits, test artifacts and reviewable diffs now; PR creation and required hosted checks follow GitHub setup later.
4. Write a search ADR addressing every decision below. Proposed choices are inputs to that stage, not claims that the architecture already specifies them.

| Decision | Required contract |
|---|---|
| Query text | Define whitespace trimming, Unicode normalization, length measurement and accent folding consistently on document and query sides. Preserve phrase/exclusion punctuation; do not reuse punctuation-stripping clustering normalization blindly. |
| Errors | Missing, blank, one-character and over-200-character `q` return 400 problem+json. Define stable codes and precedence; invalid cursor remains 400, other invalid filters/limits retain established 422 semantics. |
| Degenerate queries | Specify punctuation-only and exclusion-only queries so they cannot trigger an unrestricted scan. Proposed: 400 with a documented query error. Test tolerant web-search syntax explicitly. |
| Ranking | Specify `ts_rank_cd` weights/normalization, recency decay, UTC evaluation epoch, future-time clamp and deterministic tie-breakers. Compare title/summary weighting at equal age; do not promise title priority regardless of age. |
| Paging | Proposed: frozen ranked IDs/order in the existing bounded snapshot infrastructure, with live eligibility and query/filter rechecks. Define expiry, capacity failure, changed content, new arrivals, deletion and restart behavior; never silently truncate the candidate set. |
| Public shape | Reuse public article projections and page metadata. Decide whether relevance scores are exposed; do not expose internal tsquery, vectors or database diagnostics. |
| Filters | Category and publisher combine with AND before ranking. Retain existing slug resolution and missing/inactive-resource error conventions. |
| Autocomplete | Define optional publisher `q`, exact/prefix/fuzzy precedence, minimum length, threshold, normalization and stable ties. Scope the fuzzy fallback explicitly; keep unfiltered publisher discovery unchanged. |
| Protection | Search participates in the existing shared 120/minute quota and has an additional stricter Redis-backed quota. Proposed starting dedicated quota: 30/minute per socket IP, to be finalized in the ADR. Define whether publisher query mode shares it. |
| Freshness and workload bounds | ADR 0010 specifies scopes, epoch-bound freshness, 128-entry/16 MiB search-only response admission, existing snapshot limits and a cumulative 2s SQL budget. Preserve fail-closed limiting. |

### Tests and completion

- Record request/response/error examples for first page, continuation, no matches, accented text, expired cursor and dependency failure.
- **Done when:** Contract choices and prerequisite disposition are recorded, with no unresolved decision hidden in a dependent coding stage.

## Stage 5.1 — Add PostgreSQL search storage and indexes

**Status:** Implemented locally; [verification and rollout/rollback guidance](docs/phase-5-stage-5.1.md). Migration c510001 adds the immutable fold function, generated vector and indexes; existing public HTTP contracts are unchanged.

**Goal:** Keep searchable text correct automatically on inserts and edits.

**Primary files:** `backend/app/models/articles.py`, `models/publishers.py`, a new `backend/migrations/versions/` revision, migration integration tests.

### Steps

1. Create a new migration after the actual current head; never edit committed migrations. Verify both extensions on existing volumes and document extension privileges needed by the migration role.
2. Implement the architecture's schema-qualified immutable unaccent wrapper and stored generated weighted vector using explicit `simple` configuration: title weight A, summary weight B, with null summary handled. Validate PostgreSQL 16 function volatility and generated-expression compatibility during implementation.
3. Use identical accent/Unicode semantics for indexed documents and queries. Test precomposed and combining-mark examples. Document that changing the wrapper/dictionary rules needs recomputation of stored vectors as well as index maintenance; relabeling a function does not refresh stored values.
4. Add the FTS GIN index and the publisher-name trigram expression/column index chosen in 5.0. Keep model metadata and migration expressions aligned and preserve the existing clustering index.
5. Test an upgrade containing existing rows, new inserts and title/summary edits. Document table rewrite/index locks and a maintenance window for populated databases. No application GET performs backfill or repair.
6. Implement downgrade in dependency order. Remove only Phase 5 objects; preserve shared extensions, source rows, editorial assignments and Phase 4 indexes. Roll back application code before dropping columns it requires.

### Tests and completion

- Upgrade/downgrade/upgrade preserves data and regenerates correct vectors; null summary and accent cases pass on real PostgreSQL.
- **Done when:** Existing and new content is indexed correctly, migration round trips pass, and deployment/rollback costs are documented.

## Stage 5.2 — Define schemas, normalization and query errors

**Status:** Implemented locally; see [verification and service handoff](docs/phase-5-stage-5.2.md). Search/publisher query-mode schemas, NFC input handling, SQL-folded identity bounds and dedicated errors are available. The existing publisher route keeps its old schema until autocomplete/protection integration; no public endpoint is registered here.

**Goal:** Reject invalid input consistently before expensive work.

**Primary files:** New `schemas/search.py`, existing `schemas/public.py`, `schemas/publishers.py`, `errors.py`; a model-free normalization helper only if needed.

### Steps

1. Define search arguments and article-list envelope using the approved contract, strict unknown/repeated-key rejection, default limit 20 and maximum 100.
2. Implement search-specific 400 errors without changing the global Marshmallow 422 policy or existing tag autocomplete behavior. Keep query parsing in schemas and PostgreSQL semantic checks in services.
3. Preserve quotes and exclusions through normalization. Bind all user input in SQLAlchemy expressions; never concatenate user text into SQL or tsquery syntax.
4. Define publisher query mode separately so adding `q` does not change requests that omit it. Define the canonical identity used by both cursor binding and cache variants.

### Tests and completion

- Missing/empty/whitespace/1/2/200/201-character inputs, Unicode forms, repeated keys, unknown keys, invalid filters and oversize cursors are covered.
- **Done when:** Schemas/errors pass focused tests and strict typing; any exposed contract artifact changes are regenerated.

## Stage 5.3 — Implement matching, filtering and ranking

**Status:** Implemented locally. See [verification and Stage 5.4 handoff](docs/phase-5-stage-5.3.md). SQL matching/ranking and public projection run in an owning read-only transaction with a cumulative SQL budget. The first-batch service is internal; traversal and protected HTTP exposure remain later stages.

**Goal:** Produce correct ranked article candidates using bounded database work.

**Primary files:** New `services/search.py`; existing `services/public_eligibility.py`, `public_queries.py`; search integration fixtures.

### Steps

1. Build bound `websearch_to_tsquery` expressions using the agreed normalization and `simple` configuration; use the indexed vector match predicate.
2. Apply existing public eligibility and category/publisher filters before scoring. Use relationship predicates that do not duplicate results. Reuse bounded article projections for nested output.
3. Compute the approved `ts_rank_cd`/recency score in PostgreSQL with a fixed reference time and deterministic tie-breakers. Do not load the entire article table into Python for ranking.
4. Define SQL/resource bounds for broad and pathological queries, with clean transaction recovery and documented errors. Service reads must not flush pending caller writes, commit, ingest or repair data.
5. Create representative fixtures for title/summary weighting, phrases, exclusions, accents, mixed languages, ties and no matches.

### Tests and completion

- Search matches/ranks expected examples and excludes all Phase 4 nonpublic cases, including nested fields. Query counts remain bounded as page size increases.
- **Done when:** Matching and ranking pass real PostgreSQL tests independently of HTTP and caching.

## Stage 5.4 — Implement stable ranked pagination

**Status:** Implemented locally; see [verification and HTTP/cache handoff](docs/phase-5-stage-5.4.md). Search cursors bind canonical query/filters/policy/generation; existing ordinal v2 and bounded snapshot storage remain unchanged. Live materialization, fresh owning retries and shared fetch deadlines are implemented. Public exposure remains Stage 5.5.

**Goal:** Avoid duplicate or skipped surviving results when ranked data changes during traversal.

**Primary files:** `services/search.py`, `core/pagination.py`, `core/snapshots.py`, associated service transaction helpers and integration tests.

### Steps

1. Bind signed cursors to the search namespace, canonical query, filters, sort/rank version and snapshot identity. Reuse the ordinal snapshot cursor machinery where compatible; preserve existing Phase 4 tokens.
2. Capture order at the approved evaluation time and enforce bounded admission. Existing infrastructure has per-snapshot and aggregate limits; do not raise those silently to fit broad queries. Return the documented capacity error rather than a partial search disguised as a complete result.
3. Recheck current eligibility and query/filter membership before projecting each page. Freeze order rather than serving hidden or newly nonmatching content. Define refill/progress behavior when candidates disappear and exclude later arrivals from the original traversal.
4. Detect identity drift around construction/reuse. Restart only an owning read transaction; never roll back an active caller-owned transaction. Preserve Phase 4's 503 behavior where shared snapshot creation is unsafe.
5. Implement explicit expiry, eviction, Redis restart and malformed/tampered token behavior. A missing snapshot cannot silently restart at page one.

### Tests and completion

- Traverse at least 500 matching rows with score/time ties while inserting, editing, hiding and deleting rows; assert the documented surviving set appears once.
- Cross-query/filter/endpoint token reuse, capacity limits, expiry and READ COMMITTED/REPEATABLE READ races are covered.
- **Done when:** Pagination guarantees and failure behavior hold under real database/Redis mutation tests.

## Stage 5.5 — Expose and protect the search endpoint

**Status:** Implemented locally; see [HTTP contract/protection verification](docs/phase-5-stage-5.5.md). The registered route and current generated artifacts ship with both Redis budgets, exact CORS and no-store responses. Response caching/validators remain Stage 5.7; publisher query mode remains Stage 5.6.

**Goal:** Deliver a complete HTTP search slice with protection active from its first registration.

**Primary files:** New `api/v1/search.py`, blueprint registration, `core/public_http.py`, `extensions.py`, `config.py`, search schemas, OpenAPI and generated frontend types.

### Steps

1. Implement a thin Flask-Smorest route: schema arguments, one service call, declared response schema. Keep SQL and business decisions out of the route.
2. Add `/search` to the exact news/CORS namespace policies and enforce both shared and dedicated quotas across workers. Use the existing app-owned limiter; do not create a second extension or worker-local fallback.
3. Count invalid input, HEAD and later cached/conditional reads. Preserve OPTIONS exemptions, socket-peer identity, 429 Retry-After and limiter-outage 503/Retry-After 5. Do not trust forwarded headers.
4. Validate all HTTP success/error bodies and bodyless HEAD. Use no-store until the explicit response-cache policy in 5.7 is implemented; do not advertise validators without implementing them.
5. Export OpenAPI and generate frontend API types. Preserve existing health, article, story, discovery and update behavior.

### Tests and completion

- Tests prove shared budgets across application instances, dedicated quota enforcement, correct errors, allowed/disallowed origins and no admin CORS.
- **Done when:** The new route, schemas and protections ship together with current generated artifacts and passing HTTP tests.

## Stage 5.6 — Add publisher autocomplete and fuzzy fallback

**Status:** Implemented locally; see [verification and cache handoff](docs/phase-5-stage-5.6.md). Prefix-first/fuzzy query mode has bounded frozen navigation, shared search quotas, current generated artifacts and no-store responses. Unfiltered discovery remains on its existing contract and response policy. All 1052 application tests pass; backend dependency audit acceptance remains pending because of an existing unresolved pin and base-image pip findings recorded in that report.

**Goal:** Help clients find active publishers without changing existing discovery.

**Primary files:** `services/publishers.py`, `services/public_reference.py`, `schemas/publishers.py`, publisher integration/HTTP tests.

### Steps

1. Add the approved optional query mode to the existing publisher facade, using indexed normalized names and deterministic exact/prefix/fuzzy ordering.
2. Implement the agreed fallback only when its trigger is met. Bound candidate retrieval, use the reviewed threshold and ensure inactive publishers never appear.
3. Handle literal `%`, `_`, backslashes and punctuation safely wherever prefix matching is used. Bind values; SQL wildcard syntax must not become an undocumented query language.
4. Bind navigation state to query mode and normalization/ranking identity. Preserve old unfiltered publisher cursor handling and response shape. Handle rename, disable and snapshot expiry explicitly.
5. Apply the approved autocomplete quota policy, update cache variant identity before reuse, and regenerate OpenAPI/types.

### Tests and completion

- Exact/prefix/fuzzy examples, short inputs, diacritics, inactive outlets, wildcard literals and rename/disable paging pass.
- Requests without `q` retain their previous ordering and contract.
- **Done when:** Autocomplete works as an additive publisher feature with bounded queries and documented fallback semantics.

## Stage 5.7 — Integrate caching and conditional HTTP

**Status:** Implemented locally; see [verification, memory evidence and writer audit](docs/phase-5-stage-5.7.md). Explicit query policies use navigation-owned transactions, bounded response admission and existing HTTP validators. Performance, hosted checks and phase sign-off remain separate acceptance gates.

**Goal:** Reuse search results safely without extending stale results or mixing queries.

**Primary files:** `services/public_cache.py`, search/publisher facades, existing response/HTTP cache adapters and integration tests.

### Steps

1. Register explicit policies for search and publisher query mode. Include canonical query, filters, page/limit, sort version, scope identity and ranking epoch in the appropriate keys/bindings.
2. Use existing generation/epoch-aware identities and after-commit invalidation. Audit article edits, public eligibility changes and publisher/category metadata dependencies; do not bump versions from reads or add a competing invalidation mechanism.
3. Validate snapshot identity/expiry and cursor boundaries before serving a cached page or 304. Cache fill/hit races must not return a discarded representation.
4. Cap freshness at both the original representation deadline and the applicable rank/snapshot deadline. Preserve Age across hits and conditional responses; Redis outage cannot restart freshness indefinitely.
5. Implement ETag/If-None-Match and bodyless HEAD/304 through the existing adapter. Define failure behavior separately for response cache, ranked snapshots and limiter Redis state; a cache fallback cannot bypass the limiter's fail-closed rule.
6. Implement ADR 0010's bounded search/query-mode response admission (128 entries, 1 MiB each, 16 MiB total); the existing general response cache has no aggregate cap. Preserve existing snapshot admission limits. Measure memory behavior; never evict development data as part of an acceptance run.

### Tests and completion

- Query/filter isolation, relevant commit/rollback, unrelated writes, time epochs, lost invalidation, stale hits, repeated 304s and dependency failures pass.
- **Done when:** Cached and uncached payloads agree and freshness/security behavior matches the ADR and OpenAPI.

## Stage 5.8 — Enforce local correctness and contract acceptance

**Status:** Implemented locally; see [verification and acceptance evidence](docs/phase-5-stage-5.8.md). The required integration gate now checks Phase 5 cases and parameter variants while retaining the Phase 3/4 registries, rejects missing services/cases and skipped/xfail cases, and emits separate Phase 4 and Phase 5 ledgers. Local correctness and contract checks passed; hosted CI remains deferred, and Stage 5.9 performance acceptance is tracked separately.

**Goal:** Make omitted acceptance cases fail explicitly while hosted CI is unavailable.

**Primary files:** Proposed `tests/phase5_requirements.py`, integration/API tests, existing gate/runner integration, workflow definitions, proposed `docs/phase-5-verification.md`.

### Steps

1. Extend the mandatory registry with search cases and parameter variants while retaining every Phase 3/4 requirement. Missing service URLs, absent cases and skipped/xfail mandatory cases must fail.
2. Validate actual HTTP responses against committed OpenAPI; check HEAD/304 as protocol responses. Retain fresh-process factory exports and generated frontend type drift checks.
3. Run the full isolated backend suite, lint/format, strict mypy and all six import contracts, frontend checks/build, dependency audits, contract drift and Git-history secret scan.
4. Record exact commands, commit, counts and artifacts. Extend existing workflow definitions for future execution, but report hosted runs as **not run — no configured remote/hosted CI**.

### Tests and completion

- **Done locally when:** All mandatory correctness checks execute without skips and evidence is committed or linked. This does not satisfy hosted or performance acceptance by itself.

## Stage 5.9 — Measure search on an isolated 100k-article dataset

**Status:** Implemented locally; see [measurement method, results and retained failures](docs/phase-5-verification.md). The harness supports the complete search/autocomplete matrix and existing Phase 4 regressions, with independent preflight semantics, actual cache/capture classification and coordinated setup/timing. Local correctness passed. Measured latency targets currently fail; performance acceptance and formal phase completion remain pending.

**Goal:** Demonstrate the architecture's search p95 target and index behavior with reproducible evidence.

**Primary files:** `backend/benchmarks/`, standalone `docker-compose.benchmark.yml`, benchmark runners, proposed `docs/evidence/phase5/` and verification report.

### Steps

1. Extend the existing disposable benchmark harness; keep its database identity/empty-database guards. Never use development volumes or point truncating fixtures at development data.
2. Extend the deterministic 100k fixture with titles/summaries of controlled selectivity, accents, phrases, exclusions and filters. Keep Phase 4 benchmark scenarios available for regression comparison.
3. Record expected result semantics before timing. Measure real HTTP first pages and continuations, cold response-cache and warm-cache paths, selective/common/no-match terms, phrase/exclusion queries and filtered queries. Measure publisher autocomplete separately.
4. Warm up explicitly; record at least 300 measured requests per agreed scenario, concurrency, hardware/container budgets, SQL counts, errors, cache status and raw samples. Respect actual quotas; distribute controlled test peers without disabling production protection. Run tests, builds and benchmarks sequentially on memory-constrained machines.
5. Capture `EXPLAIN (ANALYZE, BUFFERS)` for representative FTS and autocomplete queries with realistic statistics. Prove the FTS GIN index is used for an appropriately selective query; do not force an index scan or assert every broad query must choose one.
6. Require search HTTP p95 **<150 ms on 100k articles** for the workload matrix agreed in 5.0. Separate cache hits from uncached matching cost. Profile failures, retain failed evidence and change indexes/query plans only with justification.
7. Rerun affected Phase 4 benchmarks and report regressions. Its existing failed targets remain open independently; do not relabel them as completed because search passes.

### Tests and completion

- **Done when:** Required search scenarios meet the agreed target with correct results and supporting query plans. Failed latency remains an acceptance blocker even if all correctness tests pass.

## Stage 5.10 — Document operations, consumer behavior and handoff

**Status:** Documentation delivered locally; see [consumer/operator handoff and acceptance ledger](docs/phase-5-handoff.md). Consumer contracts, migration/recovery guidance, evidence and remaining GitHub/owner actions are documented. Recorded local correctness passed; performance failed, hosted CI remains deferred and owner sign-off is pending. Final phase acceptance remains open.

**Goal:** Leave a usable contract and an accurate acceptance ledger.

**Primary files:** `docs/phase-5-handoff.md`, verification/evidence, this plan, README, architecture, AGENTS and the search ADR.

### Steps

1. Document requests, filters, phrase/exclusion syntax, accent handling, ranking, paging/restart behavior, limits, caching and errors for both web and mobile consumers.
2. Record migration order, populated-database impact, backup/rollback procedure, extension privileges, vector recomputation rules and bounded operational diagnostics. Do not describe ordinary ingestion as needing a manual reindex.
3. Link local test and benchmark evidence, including failed runs. Separate **implementation complete**, **local correctness passed**, **performance passed**, **hosted CI deferred** and **owner sign-off pending**.
4. Carry the remaining GitHub work explicitly: configure remote/repository, push the feature branch, open a PR, enable Actions, obtain the first green run and configure required checks. Do not invent run URLs or mark those tasks complete.
5. Obtain owner phase sign-off under the recorded deferrals; preserve outstanding Phase 4 obligations. Updating docs may accompany failed performance, but final acceptance remains pending until its required gates are satisfied or explicitly revised by the owner.

**Done when:** Documentation matches actual behavior and evidence, and every remaining acceptance gate has an explicit status. Formal phase completion requires the applicable performance, hosted and owner gates; a completed handoff file alone is insufficient.

## Acceptance matrix

| Requirement | Required evidence | Stage |
|---|---|---|
| Title match outranks comparable summary match | Fixed-time PostgreSQL ranking fixtures | 5.3 |
| `Oyo` matches `Ọ̀yọ́` | Stored/query normalization tests, composed/decomposed forms | 5.1–5.3 |
| Quotes and exclusions work | Real PostgreSQL matching plus HTTP contract tests | 5.3, 5.5 |
| Invalid query lengths return 400 | Missing/blank/1/201 and valid boundary variants | 5.2, 5.5 |
| Public data only; read operations do not mutate | Eligibility, nested-leak and transaction tests | 5.3–5.4 |
| Stable filtered ranked traversal | Concurrent insertion/edit/hide/delete and token-binding tests | 5.4 |
| Publisher autocomplete/fallback | Exact/prefix/fuzzy ordering and unchanged no-query behavior | 5.6 |
| Search cannot bypass quotas or CORS | Multi-app Redis, errors, HEAD/304/OPTIONS, outage tests | 5.5–5.7 |
| Cache and validators preserve identity/freshness | Commit/rollback, race, epoch, Age and expiry tests | 5.7 |
| Migration is reversible and preserves data | Populated upgrade/downgrade/upgrade | 5.1 |
| FTS GIN used; search p95 <150 ms on 100k | Representative real query plans and HTTP raw samples | 5.9 |
| Existing Phase 3/4 behavior remains valid | Full mandatory suite, artifacts and regression timings | 5.8–5.9 |
| OpenAPI/types stay current | Actual HTTP validation and regeneration comparison | Each route/schema stage, 5.8 |
| Hosted checks and formal sign-off | Future hosted run plus recorded owner decision | 5.10; currently pending/deferred |

## Stages that can be implemented together

These are sequential implementation/review batches, not a request to run multiple agents or resource-heavy jobs concurrently. Use local commits and reviewable diffs now; the same batches can become PRs once GitHub is configured.

| Batch | Stages | Why they fit together | Required stop/check |
|---|---|---|---|
| A | 5.0 | Decisions and prerequisite ledger | Settle contract and phase-entry disposition before dependent code |
| B | 5.1 | Database foundation deserves its own review | Round-trip migration and populated-data checks |
| C | **5.2 + 5.3** | Validated query input and service matching form one testable unit | Query/ranking tests pass before pagination |
| D | 5.4 | Ranked state and concurrency carry distinct risk | Mutation/isolation/expiry tests before HTTP exposure |
| E | 5.5 | Route, protection and generated contract must ship together | Protected HTTP slice; no temporarily exempt route |
| F | 5.6 | Publisher autocomplete is independently reviewable | Preserve no-query behavior and cursor compatibility |
| G | 5.7 | Response caching and HTTP validators belong together | Identity/freshness/rate tests |
| H | **5.8 + 5.9** | Acceptance registry and benchmark evidence share a review batch | Execute correctness first, benchmark afterward; keep results separate |
| I | **5.10 with H's final evidence** | Handoff should describe the measured implementation | Do not mark failed or deferred gates passed |

**Optional larger batches:** Combine **5.5 + 5.6** after 5.4 when both share settled schemas/protection; still retain separate search and autocomplete tests. Implement **5.1 + 5.2** in one batch only after 5.0, keeping migration and schema changes separately reviewable. Publisher service internals can be drafted after 5.1–5.2, but public integration waits for the protection contract.

**Keep separate:** Do not combine unresolved rank/pagination design with caching. Do not combine migration rollout with benchmark loading. Do not make GitHub setup an undeclared prerequisite for writing or locally verifying code; retain it as the explicit deferred hosted gate.

Recommended sequence: **5.0 → 5.1 → (5.2 + 5.3) → 5.4 → 5.5 → 5.6 → 5.7 → (5.8 + 5.9 + 5.10)**, subject to the prerequisite disposition in 5.0.

## Local commands and resource discipline

These runners exist now. Proposed Phase 5 test paths and search benchmark scenarios become usable only after their implementation stages.

```powershell
# Rebuild only when image contents/dependencies require it.
docker compose build api

# Disposable PostgreSQL/Redis; never development URLs.
./infra/scripts/test-backend.ps1

# Static checks with the existing backend dev image.
docker compose run --rm --no-deps api sh -c "ruff check . && ruff format --check . && python -m mypy app && lint-imports"

# Regenerate after schema/route changes, then check drift.
docker compose run --rm --no-deps openapi-export
pnpm --dir frontend types
./infra/scripts/check-contracts.ps1

# Run independently after other checks finish.
# Search/autocomplete plus the retained Phase 4 regression scenarios.
./infra/scripts/benchmark-backend.ps1 -Suite all -Samples 300 -Warmup 20 -Concurrency @(1, 4) -PauseDevelopment
```

Use the matching `.sh` runners on Linux/macOS; `make ci` runs the local aggregate and is not proof of hosted execution. Follow AGENTS.md for frontend/audit/history-scan commands. Install locked frontend dependencies before those checks. Record checks that could not run instead of marking them passed.

The test and benchmark Compose files are standalone. Never merge them with development Compose or remove database volumes to free memory. Preserve the benchmark runner's cleanup and development pause/resume behavior, and record the machine/container budgets with timing evidence.
