# Milestone 4 — Phase 4 implementation plan

> **Status (2026-11-13):** Stages 4.10–4.11 are implemented locally: mandatory Phase 3/4 gates, actual HTTP OpenAPI validation, isolated 100k-row performance tooling and the public API handoff. The current full suite passes 784 tests, including 315 integration cases without skips/xfails. See [current verification](docs/phase-4-verification.md) for measured performance and remaining acceptance, [handoff](docs/phase-4-handoff.md) and [ADR 0009](docs/adr/0009-public-api-acceptance-and-isolated-benchmarks.md). Migration c410001 adds filter indexes after c430001. The earlier Stage 4.9 checkpoint is 726 passing tests (273 integration). Hosted CI and D18 activation remain deferred by the owner; Phase 4 acceptance and sign-off are pending.
> **Scope:** Phase 4 in [architecture.md](architecture.md), especially §§5, 6, 8a, 10, 10a, 13, and 15. Follow [AGENTS.md](AGENTS.md), [README.md](README.md), and [ADR 0002](docs/adr/0002-phase-3-implementation-contracts.md).
> **Starting point:** [milestone3_plan.md](milestone3_plan.md) and [the Phase 3 handoff](docs/phase-3-handoff.md). The recorded 432-test checkpoint is historical evidence, not a fresh verification for this milestone.

This guide breaks **Phase 4: public read API** into stages a junior developer can implement and submit for review. Each stage identifies its goal, files, steps, tests, and completion criteria. Finish the prerequisite stages and their checks before starting dependent work. Stage numbers describe implementation work packages, not ingestion pipeline stages.

## What this phase delivers

The Flask API will expose the ingested news to both Next.js and future mobile clients. Readers can browse the latest articles, filter by category/tag/publisher, inspect stories and their coverage, and poll for new headlines. Responses use explicit public schemas, cursor pagination, consistent errors, versioned caching, conditional requests, rate limits, and allowlisted CORS.

For example, a newly committed visible article becomes available through `/api/v1/articles`, appears under its public story, and contributes correctly to `/api/v1/updates`. A held article must remain absent from lists, details, nested story coverage, and counts.

### Endpoint inventory

All paths below are prefixed with `/api/v1`. Every new operation is read-only.

| Endpoint | Phase 4 behavior | Main stage |
|---|---|---|
| `GET /articles` | Latest articles; `category`, `tag`, `publisher`, `since`, `cursor`, `limit` | 4.3 |
| `GET /articles/{id}` | Public article with publisher, categories, tags, and `story_id` | 4.3 |
| `GET /categories` | Ordered category list | 4.4 |
| `GET /tags` | Active tags; `kind`, literal `q` autocomplete, cursor/limit | 4.4 |
| `GET /tags/{slug}` | Active tag detail | 4.4 |
| `GET /publishers` | Active publisher list | 4.4 |
| `GET /publishers/{slug}` | Active publisher detail | 4.4 |
| `GET /stories` | Ranked public stories; category/tag filters, lead, publisher count, first three other outlets | 4.5 |
| `GET /stories/{id}` | Story detail with public coverage accessible through bounded pagination | 4.5 |
| `GET /updates` | `since=<version>` returns `data: {version, new_count}` | 4.6 |
| Existing health endpoints | Preserve the existing bodies, errors, and probe behavior | Regression throughout |

`/search` belongs to Phase 5 even though it appears in architecture §10's target endpoint table. Tag-name autocomplete is part of this phase; article full-text search is not. Media processing/storage remains Phase 6, news pages and the revalidation receiver Phase 7, and admin routes Phase 8. Return `image: null` until a separately implemented trusted media path exists. Never expose a publisher-origin image URL or enqueue media processing from a GET request.

## Existing implementation to build on

| Existing file or feature | Current behavior | Phase 4 work |
|---|---|---|
| `backend/app/api/v1/health.py`, `api/v1/__init__.py` | Flask-Smorest health, article, discovery, story, and polling blueprints | Register public domain blueprints using the same pattern |
| `schemas/common.py`, `schemas/health.py`, `errors.py` | Problem schema, health envelopes, central handlers | Add public resource/query/envelope schemas and a precise cursor error contract |
| `services/articles.py`, `stories.py` | Ingestion writes and public cluster maintenance | Add read operations without changing transaction ownership |
| `services/categories.py`, `tags.py`, `publishers.py` | Classification, dictionary, source operations | Add public discovery/detail queries |
| `models/` and migration `c31a001` | Required news entities and relationships | Reuse tables; add only reviewed indexes or persistence required by the approved read contracts |
| `core/cache.py`, `services/cache_scopes.py` | Commit-only invalidation, generation/epoch-aware versions | Build response-cache consumers using `read_versions(...).identity` |
| `services/stories.py` | Eligible-member rules and six-hour score decay | Reuse eligibility policy and calculate ranking at read time |
| `core/pagination.py` | Stage 4.1 bounded, signed, versioned cursor codec | Add service integration and approved snapshot storage in later stages |
| `extensions.py`, `config.py` | App-owned Redis and existing public CORS settings | Add the planned Flask-Limiter extension and tighten public-only CORS coverage |
| `docs/openapi/v1.json`, frontend generated types | Public health, article, discovery, story, and polling contracts | Regenerate incrementally with every new route/schema |
| CI, disposable runners, `tests/phase3_gates.py` | Real PostgreSQL/Redis acceptance and artifact upload | Retain Phase 3 gates and add mandatory public-read coverage |

Article pagination, durable arrival allocation, navigation snapshots, ranked stories, update polling, response caching, HTTP validators, and Stage 4.9's Flask-Limiter/public CORS policy are implemented. A cache version is an invalidation marker; its numeric difference is not an article count.

## Stage overview

Stages **4.0–4.11 are implemented locally**. [Current verification](docs/phase-4-verification.md) records acceptance checks and measured performance; [the handoff](docs/phase-4-handoff.md) documents the consumer and operations contract. The earlier [Stage 4.9 evidence](docs/phase-4-stage-4.9.md) and [Stages 4.7–4.8 evidence](docs/phase-4-stages-4.7-4.8.md) preserve their historical checkpoints. Hosted CI is explicitly deferred. Phase 4 acceptance still requires the stated performance targets and owner sign-off.

| Stage | Deliverable | Depends on |
|---|---|---|
| 4.0 | Phase 3 closure, baseline, and reviewed read contracts | Phase 3 acceptance |
| 4.1 | Public schemas, cursor primitives, and error contracts | 4.0 |
| 4.2 | Shared public eligibility and bounded query projections | 4.1 |
| 4.3 | Article list/detail endpoints and stable chronological paging | 4.2 |
| 4.4 | Category, tag, and publisher endpoints | 4.2 |
| 4.5 | Ranked story list/detail endpoints | 4.3–4.4 |
| 4.6 | Accurate update polling and version semantics | 4.3, 4.0 decisions |
| 4.7 | Redis response caching and freshness safeguards | 4.3–4.6 |
| 4.8 | ETag, conditional GET, and HTTP freshness | 4.7 |
| 4.9 | Distributed rate limits and public-only CORS | 4.8 |
| 4.10 | Full integration gates, contract checks, and performance evidence | 4.9 |
| 4.11 | Documentation, final checks, and handoff | 4.10 |

For each implementation stage: write the failing behavior test where appropriate, implement the smallest complete change, run relevant checks, regenerate contracts when routes/schemas change, and record evidence in its PR. Do not postpone all tests or OpenAPI work until Stage 4.10.

## Stage 4.0 — Close prerequisites and settle the read contracts

**Goal:** Give subsequent stages clear behavior to implement and a trustworthy baseline.

**Primary files:** Phase 3 fix/tests, this plan, `docs/adr/`, and a proposed `docs/phase-4-stage-4.0.md` evidence report.

### Steps

1. Resolve the reviewed Phase 3 race in a focused prerequisite fix: concurrent feeds from the same publisher can pass Stage 4 before either commits, while the locked save path rechecks only URL/GUID. Recheck the applicable 72-hour content-hash rule under the assignment lock. Preserve short/generic-title exclusions and level-3 skip behavior. Add a synchronized two-feed pipeline regression demonstrating one stored article/story; prove it fails before the fix.
2. Complete Phase 3 hosted checks and obtain phase sign-off as required by architecture §15. Record the D18 owner decision explicitly; do not activate the review drafts implicitly. Planning this document does not grant that sign-off.
3. Start implementation from the accepted base on a `feat/phase-4-...` branch. Run the existing full isolated suite, static checks, and contract generation; record actual results. Preserve existing ingested data. Resolve the corpus checksum portability issue observed during Stage 4.1: a Git archive emits different bytes from this Windows working copy and fails the existing quality fixture integrity check. Verify the recorded digest in a fresh Linux checkout before claiming hosted acceptance; see [Stage 4.1 execution notes](docs/phase-4-stage-4.1.md).
4. Write a reviewed contract decision record using the next available ADR number for significant additions. Settle the table below before dependent coding. These are implementation gaps to resolve, not contradictions to silently overwrite in the architecture.

| Decision | Required outcome before implementation |
|---|---|
| Query validation | Define default limit (proposed: 20), reject limits outside 1–100, unknown/repeated parameters, UTC `since` semantics, and filter combinations. Proposed unknown filter slug behavior: 404; known filter with no matches: empty 200. Record the final choice consistently. |
| Public fields and visibility | List allowed fields and nested shapes. Use visible, nonduplicate articles with active publisher/feed, consistent with ADR 0002; inactive tags are excluded. Decide whether stricter approval/age rules are needed and align aggregate calculations if introducing them. |
| Chronological pagination | Keep `(published_at, id)` ordering and a strict tuple boundary. Define the initial traversal boundary and behavior for later/backdated inserts, removal, and visibility changes. The 500-row acceptance fixture must traverse its original eligible set once under concurrent insertion. Do not promise a cross-request database snapshot without implementing one. |
| Ranked and reference pagination | A publication-time cursor cannot paginate score-ordered stories or name-ordered tags. Specify endpoint-specific sort keys, tie-breakers, filter binding, expiry, and a stable story ranking snapshot. A proposed bounded server-side ranking snapshot needs lifetime/storage limits, missing-snapshot behavior, and an ADR; merely freezing the clock does not freeze changing membership/counts. |
| Story detail size | Architecture promises access to all coverage. Define a paginated member collection and its `meta.next_cursor`; never truncate coverage silently or return an unbounded array. Preserve live eligibility checks even when paging a ranking snapshot. |
| Update counting | Define what counts as a new headline, how a client obtains its starting version, the observation boundary, and reset/expired-token behavior. Proposed meaning: newly committed public article arrivals, excluding duplicate metadata edits and retention. Decide explicitly how later approval/re-enabling should behave. |
| Durable update ordering | Existing scope counters, allocated article IDs, `fetched_at`, and publication dates do not establish commit order. Design a bounded, indexed count source. A proposed transactionally assigned arrival sequence under the existing writer lock requires a reviewed migration, save-service integration, rollback tests, and retention policy. Prove that out-of-order transaction completion cannot skip arrivals. |
| Cache coherence | Document per-endpoint dependencies, variant keys, version/read ordering, and the 60-second maximum data age. Metadata lists need coverage for metadata edits too; existing article hooks alone do not cover every category/publisher edit. |
| Time-dependent representations | Story scores change with time even without a commit. Define a bounded evaluation epoch and include it in cache/validator identity when scores are returned. Define behavior at epoch and cursor expiry boundaries. |
| Rate policy | Confirm the public per-IP limit (architecture suggests 120/min), probe/preflight exemptions, trusted proxy policy, and limiter Redis-outage behavior. Treat this as security configuration. |

5. Keep a concrete example request/response and error for each endpoint in the contract report. Decide the exact `meta` keys, including `next_cursor`, `has_more`, and any update baseline/freshness metadata. Avoid expensive total counts unless required.

### Tests and completion

- Phase 3 regression is fixed and existing gates remain green; sign-off and hosted evidence are linked.
- Contract examples cover concurrent/backdated arrivals, changing story ranks, missing Redis state, and invalid/expired cursors.
- **Done when:** Each decision has an explicit outcome that a junior developer can implement, and migration needs are known. Outstanding decisions block their dependent stage.

## Stage 4.1 — Build public schemas and pagination primitives

**Status:** Implemented locally. See [the contract ADR](docs/adr/0003-public-contract-foundations.md) and [verification evidence and limits](docs/phase-4-stage-4.1.md). Shared public fields live in `schemas/public.py`; the existing problem/health contracts remain unchanged. No production news routes are registered yet.

**Goal:** Establish validated inputs and explicit response contracts before adding queries.

**Primary files:** `core/pagination.py` (new), `schemas/common.py`, domain schema modules (new), and `errors.py` if a dedicated bad-cursor exception is needed.

### Steps

1. Add Marshmallow query schemas for IDs/slugs, filters, timestamps, cursor, and bounded limit. Validate lengths and supported enum/sort values before database access.
2. Implement versioned opaque cursor encode/decode helpers in `core/`. Keep them independent of models/services. Bound input size, validate types and UTC timestamps, and bind cursors to their endpoint, filters, and sort policy. Use integrity protection if the approved snapshot protocol requires it; encoding alone is not authentication.
3. Return HTTP **400** problem+json for invalid cursors. The existing `ValidationFailed` exception is 422; preserve its existing uses and deliberately implement the required cursor status.
4. Define explicit public article, publisher, category, tag, story, update, and paginated-envelope schemas. Allowlist fields; do not dump ORM objects generically. Keep UTC timestamps, snake_case, numeric error status, and `X-Request-ID`.
5. Describe `image: null` and the future additive media shape without exposing `Image.source_url`, feed URLs, flags, review reasons, fetch errors, or internal alias metadata.

### Tests and completion

- Cursor round trips; malformed/oversized tokens; wrong endpoint/filter; invalid timestamps; unsupported versions; expired snapshot behavior.
- `limit=1000`, zero/negative limits, invalid enum/ID/slug, and duplicate query keys follow the approved contract.
- **Done when:** Schema and codec unit tests pass, strict mypy passes, and existing health/error behavior is unchanged. Generated artifacts describe any newly exposed schema changes.

## Stage 4.2 — Centralize public eligibility and query projections

**Status:** Implemented locally; [Stage 4.2 evidence](docs/phase-4-stage-4.2.md) records the shared policy, bounded views, and verification. Public routes remain later stages.

**Goal:** Ensure every endpoint and nested resource uses the same visibility rules.

**Primary files:** Domain `services/` modules; an optional `services/public_queries.py` for shared query helpers; integration factories/tests.

### Steps

1. Extract/reuse the predicates already represented by `services.stories.eligible_member_ids`. Keep SQLAlchemy queries in services. Avoid a repository layer and avoid putting model-aware filtering in `core/`.
2. Create reusable typed projections for public resources. Services return bounded data; Marshmallow performs public serialization. Read operations must not commit, trigger ingestion, or repair aggregates by writing during a GET.
3. Use `EXISTS` predicates for article category/tag filtering where appropriate so many-to-many links do not duplicate list rows. Load nested data in bounded batches/eager loads; avoid one query per result.
4. Filter nested tags, lead articles, member articles, and outlet previews. Exclude zero-eligible-member stories and inactive publishers. Define 404 consistently for a missing or nonpublic detail resource.
5. Build fixtures containing visible, held, hidden, duplicate, inactive-feed, inactive-publisher, and inactive-tag cases. Include locked stories and a lead that becomes ineligible.

### Tests and completion

- No excluded data leaks through any projection, count, lead, or nested relation.
- Public queries issue no INSERT/UPDATE/DELETE or commit; query count remains bounded as page size increases.
- **Done when:** Shared eligibility tests pass against real PostgreSQL and existing aggregate tests still agree with the read policy.

## Stage 4.3 — Implement article list and detail

**Status:** Implemented and verified locally. See [batch evidence](docs/phase-4-stages-4.3-4.4.md) and [ADR 0005](docs/adr/0005-phase-4-public-endpoints.md).

**Goal:** Deliver the first complete public vertical slice with stable chronological pagination.

**Primary files:** `services/articles.py`, `schemas/articles.py`, `api/v1/articles.py`, blueprint registration, and article API/integration tests.

### Steps

1. Implement list and detail service functions using Stage 4.2 projections. Apply category, tag, publisher, and `since` predicates before pagination.
2. Order descending by `(published_at, id)` and use the strict tuple boundary from the cursor. Fetch `limit + 1` to detect another page, then return only `limit` records. Use no offsets.
3. Implement the approved traversal boundary. Add tests for equal publication timestamps and backdated articles inserted while a traversal is in progress. If a stronger snapshot needs persistence, deliver its reviewed migration here.
4. Add thin Flask-Smorest routes: validated arguments → one service call → declared response schema. Register their blueprints in `api/v1/__init__.py`.
5. Return publisher/categories/tags/story ID in article detail, with a null image. Regenerate the public OpenAPI document and frontend types in this stage.

### Tests and completion

- Traverse 500 seeded eligible articles while inserting new rows: each member of the agreed original traversal set appears once, with no gaps or duplicates.
- Combined filters, timestamp ties, empty results, final page, invalid cursor, and nonpublic detail return the documented results.
- **Done when:** Article routes pass HTTP/schema tests and real-service pagination tests, and generated contracts are committed with the implementation.

## Stage 4.4 — Implement category, tag, and publisher discovery

**Status:** Implemented and verified locally. See [batch evidence](docs/phase-4-stages-4.3-4.4.md) and [ADR 0005](docs/adr/0005-phase-4-public-endpoints.md).

**Goal:** Supply safe metadata for navigation and filters.

**Primary files:** Matching `services/`, `schemas/`, and `api/v1/` domain modules; blueprint registration.

### Steps

1. Implement categories in deterministic `(sort_order, slug, id)` order and publishers/tags in their approved stable order, using the endpoint-specific cursor format.
2. Expose only active tags/publishers. Return 404 for inactive or missing detail slugs. Keep public descriptions and identifying fields separate from source operations/health metadata.
3. Implement tag `kind` filtering and bounded literal `q` matching. Escape SQL wildcard characters when matching literal user text and bind parameters. Select a deterministic prefix/substring policy in Stage 4.0; full-text article search remains Phase 5.
4. Apply the maximum list limit to metadata lists too. Include all eligible records through pagination rather than assuming the seed dictionary will stay small.
5. Register routes and regenerate OpenAPI/types. Verify embedded article metadata agrees with standalone detail resources.

### Tests and completion

- Stable ordering, pagination ties, inactive exclusions, unknown slugs, all supported kinds, and literal `%`/`_` queries are covered.
- Responses contain no feed credentials/URLs or editorial metadata.
- **Done when:** All five discovery/detail routes meet their contracts and article filter integration passes.

## Stage 4.5 — Implement ranked stories and story coverage

**Status:** Implemented locally. See [batch evidence](docs/phase-4-stages-4.5-4.6.md) and [ADR 0006](docs/adr/0006-story-ranking-and-update-polling.md). Combined category/tag filters match the same eligible member; rank/counts include all eligible members.

**Goal:** Present meaningful multi-publisher stories with safe, stable navigation.

**Primary files:** `services/stories.py`, `schemas/stories.py`, `api/v1/stories.py`, approved snapshot persistence/helper files if needed.

### Steps

1. Calculate effective score from `publisher_count ** 0.8 * 2 ** (-age_hours / 6)` using a common UTC reference time and age clamped at zero. Do not rank different clusters by scores persisted at unrelated save times.
2. Filter categories/tags using the approved meaning (primary category versus any eligible member must be explicit), then order by effective score and stable tie-breakers in SQL. Do not fetch the whole table and sort it in Python.
3. Implement the approved ranking snapshot/cursor mechanism, its resource bounds, and expiry behavior. Reapply public eligibility on every page so a snapshot cannot expose a subsequently hidden article.
4. Return the eligible lead, public publisher count, and up to three distinct other outlets. Exclude the lead's publisher from that preview and choose its ordering deterministically. Multiple articles from one outlet must not inflate the distinct count.
5. Implement story detail with bounded member pages, covering every eligible article across pages. Preserve locked manual leads when valid and use the approved safe fallback when a lead is no longer public; perform no write-side repair from the route.
6. Regenerate contracts/types and test pagination while new coverage changes a story's count/lead/rank.

### Tests and completion

- Five outlets in the last hour outrank a single-outlet story from ten minutes ago.
- Frozen-time tests verify decay, future-date clamping, ties, and cache epoch expectations.
- Locked stories, zero-public-member stories, inactive outlets, nested visibility, and ranking snapshot expiry are covered.
- **Done when:** Both endpoints meet the ranking, disclosure, and bounded-pagination contracts under concurrent changes.

## Stage 4.6 — Implement accurate update polling

**Status:** Implemented locally using c430001's existing committed-arrival state; no new migration. See [batch evidence](docs/phase-4-stages-4.5-4.6.md) and [ADR 0006](docs/adr/0006-story-ranking-and-update-polling.md). Correctness is tested; the HTTP p95 target remains Stage 4.10.

**Goal:** Return a correct, inexpensive new-headline count.

**Primary files:** `services/updates.py`, `schemas/updates.py`, `api/v1/updates.py` (new), plus the approved arrival/version persistence and migration if required.

### Steps

1. Implement the Stage 4.0 update protocol and the way the initial article-list response supplies a matching polling baseline. Read the list and its baseline consistently so a commit between those reads is neither lost nor counted twice.
2. If the chosen design introduces an arrival marker/ledger, write it in the owning article transaction with the approved serialization order. Preserve rollback, duplicate skips, existing lock order, and post-commit cache publication. Give historical rows an explicit baseline without reclassifying/reclustering them.
3. Count qualifying arrivals after the supplied boundary and return the new observation version. Do not subtract Redis scope counters: category merges, retention, and other invalidations change those counters without adding articles.
4. Define bounded token/history retention and the client's resynchronization response for old, unknown, or reset versions. A Redis reset or outage must not silently return a fabricated exact count.
5. Keep the query indexed and independent of article-body serialization. If category/tag/publisher polling is approved as an additive extension, bind the token to the filter and apply the same visibility rules as article lists.
6. Register the route, document initial/unchanged/advanced/reset responses, and regenerate contracts/types.

### Tests and completion

- Exactly N eligible committed arrivals yield N; rollbacks, duplicate replays, metadata-only merges, and retention produce the agreed results.
- Independent transactions completing out of order, missing publication dates, backdated news, visibility changes, and Redis resets cannot silently lose arrivals.
- **Done when:** Count correctness is established against PostgreSQL. Stage 4.10 measures HTTP p95 below 20 ms under the documented workload.

## Stage 4.7 — Add versioned Redis response caching

**Status:** Implemented locally. See [batch evidence](docs/phase-4-stages-4.7-4.8.md) and [ADR 0007](docs/adr/0007-public-response-cache-and-http-freshness.md). Final performance evidence remains Stage 4.10.

**Goal:** Reuse public results safely while honoring committed changes and the hard freshness limit.

**Primary files:** `core/cache.py` or a focused primitive response-cache helper; domain read services; cache integration tests.

### Steps

1. Build keys from endpoint/schema revision, normalized filters, cursor/limit/sort, and `read_versions(scopes).identity`. Include any ranking epoch/snapshot identity. Never use bare `v:global` or another numeric counter as the whole generation identity.
2. Make a dependency table for every endpoint, including detail responses and nested resources. Prefer precise scopes so unrelated changes can retain a validator; include the internal dictionary dependency where tag metadata requires it. For metadata with no complete invalidation producer, document and test the TTL fallback or add the required service-owned producer. Do not claim immediate invalidation without one.
3. Cache JSON-safe public projections with their original generation timestamp and fixed expiry. Final responses still pass through declared Marshmallow schemas. Do not cache ORM instances, session state, error responses, or private information.
4. Protect cache fill from commit races: capture versions before the data query, verify them after building the result, and discard/retry a fill if they changed. Bound retries and bypass caching under sustained churn. Never label an older query result with a newer generation read afterward.
5. Limit data age to 60 seconds from generation. Reading or copying a cached result must not renew its freshness. Handle corrupt values, failed GET/SET, missing keys, partial eviction, and server restarts by querying the database safely.
6. Keep the generic helper model-free. Domain services choose dependencies and perform queries; GET requests must not call write-side invalidation or enqueue refresh tasks.

### Tests and completion

- A committed relevant save changes the next read; a rollback does not. Unrelated scopes retain their identity.
- A synchronized commit during cache fill cannot poison the new generation with old data.
- Redis errors/reset/eviction and expiry tests prove database fallback and bounded freshness.
- **Done when:** Cached and uncached payloads agree and the cache has no route/service import-boundary violations.

## Stage 4.8 — Add ETags, conditional GET, and freshness headers

**Status:** Implemented locally. See [batch evidence](docs/phase-4-stages-4.7-4.8.md) and [ADR 0007](docs/adr/0007-public-response-cache-and-http-freshness.md). Final performance evidence remains Stage 4.10.

**Goal:** Support efficient HTTP reads without extending stale data indefinitely.

**Primary files:** Public response integration at the factory/extensions boundary, schemas/services as needed, HTTP cache tests, OpenAPI headers/responses.

### Steps

1. Derive validators from the response variant and scope identity, plus representation content/time identity where needed. A stable scope counter alone is insufficient if ranking time or a TTL-only metadata update changes the payload.
2. Implement `If-None-Match` handling through a reusable HTTP adapter/hook that preserves thin routes. Test multiple validators, wildcard, and the selected weak/strong comparison behavior for GET/HEAD.
3. Return bodyless 304 with the applicable ETag/cache/CORS headers. A 304 is the deliberate HTTP exception to JSON success envelopes; describe it as such in OpenAPI.
4. Follow ADR 0002's `public, max-age=60, must-revalidate` policy while preserving the cached representation's age. Use correct `Age`/remaining-freshness handling so a result already 59 seconds old cannot gain another 60 seconds downstream.
5. Once the representation expires, recheck current data before returning 304, even when version publication was lost. Repeated conditional requests must not extend an outdated body forever. On uncertain version/freshness state, bypass shared caching and use the documented safe response policy.
6. Preserve request IDs and correct `Vary: Origin` behavior. Define error and health cache policies separately; do not accidentally cache dependency readiness results as public news.

### Tests and completion

- Matching unchanged response → 304/no body; changed response → 200/new validator; unrelated scope → valid 304.
- Fake-clock tests cover 59-second Redis hits, downstream age, repeated 304s, lost invalidation, and time-dependent story scores.
- **Done when:** HTTP behavior meets the 60-second contract, including Redis failure paths, and all response variants are documented.

## Stage 4.9 — Add distributed rate limits and restrict CORS

**Status:** Implemented locally using ADR 0004's reviewed policy. See [ADR 0008](docs/adr/0008-public-rate-limits-and-cors.md) and [verification](docs/phase-4-stage-4.9.md). No new migration or environment variable.

**Goal:** Protect public reads consistently across application workers.

**Primary files:** `extensions.py`, `config.py`, factory wiring, `errors.py`, pinned dependency manifests, and HTTP integration tests.

### Steps

1. Add the architecture's Flask-Limiter dependency using the repository's current pinned requirements workflow; keep `pyproject.toml` and requirements files aligned. Check compatible versions during implementation and document the reason. Rebuild the backend dev image.
2. Create the extension once in `extensions.py`, initialize per app, and use Redis-backed shared state. Keep policy in the approved security configuration and test multiple app instances sharing the same limit.
3. Apply the agreed public limit and exemptions. Cached responses and conditional requests must not accidentally bypass protection. Preserve liveness/readiness operation according to the reviewed probe policy.
4. Return 429 problem+json with stable `rate_limited` code and `Retry-After`; retain the central error handler. Implement and test the approved Redis-outage behavior rather than relying on library defaults.
5. Resolve client IP from the trusted deployment boundary. Do not trust arbitrary `X-Forwarded-For` headers or enable broad proxy trust before the deployment defines it.
6. Restrict CORS to intended public paths. The current `/api/*` matcher is broader than the target policy: `/api/v1/admin/*` must get no CORS headers, including error/preflight responses. Keep explicit origins, no credentials, allowed read methods, and expose needed ETag/Retry-After/request-ID/freshness headers.

### Tests and completion

- Shared limits across apps, reset windows, spoofed forwarding headers, Redis failure, and 429 headers/body are covered.
- Allowed/disallowed origins, OPTIONS, errors, and 304 responses obey CORS; admin paths never receive CORS headers.
- **Done when:** Security tests, audits, types, and existing health regressions pass.

## Stage 4.10 — Enforce integration, contract, and performance gates

**Status:** Implemented locally. The full mandatory suite passes 784 tests (315 integration), with no skips/xfails. The final 100k-row benchmark fails the required latency targets, so Stage 4.10 acceptance is not complete. See [verification](docs/phase-4-verification.md) for actual checks, measured timing and outstanding acceptance. Hosted CI remains owner-deferred.

**Goal:** Demonstrate the architecture's acceptance criteria with repeatable evidence.

**Primary files:** `tests/integration/`, `tests/api/`, test gate configuration, `.github/workflows/ci.yml`, and a proposed `docs/phase-4-verification.md` report.

### Steps

1. Add required Phase 4 cases to the acceptance mechanism while retaining all Phase 3 cases. Missing service URLs, missing required cases, skips, and xfails must fail mandatory runs.
2. Put HTTP tests that use real databases under `tests/integration/` or deliberately provide its isolated fixtures and integration marker. The existing CI integration job selects that directory; new database-dependent tests must actually be selected and executed there.
3. Validate success/error payloads against the generated OpenAPI contract, and explicitly test protocol-only responses such as 304/HEAD. Retain cold/repeated factory export checks and frontend generated-type drift checks.
4. Create a reproducible 100,000-article fixture loader for a disposable benchmark database, with realistic category/tag associations, publishers, and stories. Never load or truncate the development ingestion database for a benchmark.
5. Measure end-to-end local HTTP latency with warm-up, sample counts, hardware/container limits, concurrency, dataset distribution, and cached/uncached results recorded separately. Required targets: article list p95 **<100 ms** on 100k rows; update polling p95 **<20 ms** on the documented workload. Do not substitute one Redis-hit timing for endpoint evidence.
6. Capture representative `EXPLAIN (ANALYZE, BUFFERS)` plans for pagination, filters, story ranking, and update counts. Add only justified indexes through reviewed, reversible migrations; rerun query plans after changes.
7. Keep deterministic correctness/query-count gates in CI. Run reproducible performance checks in a documented controlled environment and attach results; noisy hosted timing is not a reason to omit performance acceptance or claim unmeasured numbers.
8. Run the full repository checks: lint/format, strict types, six import contracts, backend unit/integration tests, frontend checks/build, audits, contract drift, and Git-history secret scan. Link the green hosted run and artifacts.

### Required acceptance matrix

| Requirement | Required evidence |
|---|---|
| Public data only, including nested fields | Shared eligibility and API leak tests for all resource families |
| 500-row traversal under concurrent insertion | Real PostgreSQL pagination test with ties and backdated arrivals |
| Five-outlet story outranks recent singleton | Frozen-time ranking integration test |
| Stable ranked pagination under membership changes | Approved ranking snapshot/cursor tests |
| Next read reflects committed relevant changes | Service save → version publication → cached HTTP read test |
| Rollback causes no public invalidation | Existing transaction tests plus public-read integration |
| Unchanged scope supports 304 | Conditional HTTP tests with unrelated writes |
| Hard 60-second data age | Fake-clock multi-layer age/304/outage tests |
| Correct `new_count` | Commit-order, duplicate, rollback, visibility, and reset tests |
| Invalid cursor returns 400; limit capped at 100 | HTTP query-validation tests |
| Rate limit returns 429 and Retry-After | Real shared-Redis limiter tests |
| Explicit public CORS; none on admin | Allowed/disallowed origin and preflight/error tests |
| Article p95 <100 ms on 100k rows | Reproducible benchmark report and query plans |
| Updates p95 <20 ms | Reproducible endpoint benchmark |
| Contract artifacts stay current | OpenAPI/type drift and fresh-process factory tests |
| Prior ingestion behavior remains valid | Full mandatory Phase 3 suite, including the dedup race fix |

**Done when:** Required correctness gates execute without skips in hosted CI, migration round trips pass, and measured performance evidence meets the stated targets.

## Stage 4.11 — Document and hand off

**Status:** The local [API and operations handoff](docs/phase-4-handoff.md), guides and ADR 0009 are delivered. Phase sign-off remains pending; Phase 5 has not started.

**Goal:** Leave a documented public API and an honest acceptance record.

**Primary files:** This plan, `architecture.md`, `AGENTS.md`, `README.md`, approved ADRs, contract artifacts, and a proposed `docs/phase-4-handoff.md`.

### Steps

1. Record completed stages, PR/commit references, actual tests, hosted run links, query plans, and benchmark conditions. Distinguish historical checkpoints from current results.
2. Document endpoint fields/filters, cursor and snapshot expiry, exact update-count semantics, public eligibility, cache dependencies, freshness/ETag behavior, rate policy, and failure behavior with copyable request examples.
3. Document any new migrations and rollback compatibility, arrival/snapshot retention, configuration placeholders, and operational checks. Preserve existing editorial data and inactive D18 drafts unless separately approved.
4. Keep OpenAPI and generated frontend types current. The Next.js shell need not become a news UI in this phase; document how Phase 7 will consume the contracts.
5. Keep the revalidation sender disabled until the Phase 7 receiver and external `/internal/*` denial exist. Record media/search/admin/deployment boundaries accurately.
6. Obtain phase sign-off before beginning Phase 5. Do not mark Phase 4 complete based on local tests alone when hosted checks or performance evidence remain outstanding.

**Done when:** The acceptance matrix is green, documentation matches the implemented API, and the owner has the evidence needed for phase sign-off.

## Commands for the developer

Use the current pinned requirements workflow; `uv.lock` and some target-architecture commands are still absent. The following commands already exist. Paths for new focused tests should be used only after those files are implemented.

```powershell
# Repository root: disposable PostgreSQL/Redis, migrations, full mandatory tests.
docker compose build api
./infra/scripts/test-backend.ps1

# Example targeted run after the proposed article test exists.
./infra/scripts/test-backend.ps1 -PytestArgs @('tests/integration/test_public_articles.py')

# Backend static checks; existing dev image, no dependency services needed.
docker compose run --rm --no-deps api sh -c "ruff check . && ruff format --check . && python -m mypy app && lint-imports"

# Contract regeneration after route/schema changes.
docker compose run --rm --no-deps openapi-export
pnpm --dir frontend types
```

From `backend/` with the installed Python environment:

```bash
python -m pytest -m "not integration"
python -m ruff check .
python -m ruff format --check .
python -m mypy app
lint-imports
python export_openapi.py
```

Linux/macOS can use `bash ./infra/scripts/test-backend.sh` for the full isolated suite and `make ci` for the existing aggregate. Run `pnpm --dir frontend install --frozen-lockfile` before frontend checks. Follow AGENTS.md for audit/build/secret-scan equivalents and record checks that cannot run.

Integration fixtures truncate tables. Never combine `docker-compose.test.yml` with the development Compose file or point test URLs at development/production data. Performance fixtures need the same isolation. Do not claim that `make ci` alone checked generated artifact drift: run the explicit OpenAPI/type regeneration comparison and hosted workflow too.

## Suggested PR sequence and safe batches

| PR | Scope | Review focus |
|---|---|---|
| Prerequisite | Phase 3 dedup race fix and phase closure | Concurrent pipeline regression; acceptance evidence |
| 1 | Stage 4.0 | Reviewed API, cursor, update-count, and freshness decisions |
| 2 | Stages 4.1–4.2 | Schemas, cursor validation, eligibility and query boundaries |
| 3 | Stage 4.3 | Article vertical slice and concurrent pagination |
| 4 | Stage 4.4 | Discovery endpoints and literal autocomplete |
| 5 | Stage 4.5 | Ranking correctness, snapshot bounds, nested visibility |
| 6 | Stage 4.6 | Exact update counting and transaction ordering |
| 7 | Stages 4.7–4.8 | Cache fill races, generation identity, age and HTTP validators |
| 8 | Stage 4.9 | Shared rate limiting, proxy assumptions, CORS |
| 9 | Stages 4.10–4.11 | Hosted gates, performance evidence, documentation and sign-off |

Stages 4.3 and 4.4 can be developed separately after 4.2, but a junior developer should finish and verify one vertical slice at a time. Keep story pagination and update counting as separate reviews because they introduce the most subtle state/concurrency behavior. Do not batch those unresolved designs into the cache implementation.
