# Milestone 3 — Phase 3 implementation plan

> **Status (2026-11-08):** Implementation through Stages 3.0–3.10 is ready for review, including required integration CI, measured quality artifacts, and real cross-process refresh verification. See [the Phase 3 handoff](docs/phase-3-handoff.md). Phase acceptance still requires the first green hosted run and owner sign-off; this checkout has no Git remote, so no hosted result is claimed. Phase 4 has not started. D18 activation remains pending and refresh delivery stays disabled until Phase 7. [Stage 3.4 limitations](docs/phase-3-stage-3.4.md) and [ADR 0002](docs/adr/0002-phase-3-implementation-contracts.md) remain in force.
> **Scope:** Phase 3 in [architecture.md](architecture.md), especially §§5, 7, 7d, 8a, 10a, 13, and 15.
> **Starting point:** The latest [AGENTS.md](AGENTS.md) checkpoint records Phases 0–2 as complete. Historical test counts are not a fresh verification.

This guide breaks Phase 3 into small stages a junior developer can implement and submit for review. Complete each stage's tests before moving on. The implementation stages below are work packages; they do not replace the application's seven ingestion stages.

Unlike [milestone2_plan.md](milestone2_plan.md), which covers Phase 0's tooling milestone, this file covers **Phase 3: categorise and tag, story clustering, and cache invalidation**.

## What this phase delivers

After this phase, a new article passes through all seven ingestion stages:

```text
1. Fetch approved source
2. Parse entries
3. Normalise and validate
4. Check existing articles
5. Assign categories and tags
6. Save article and assign/update its story cluster atomically
7. Invalidate affected cache scopes and schedule refresh after commit
```

For example, an article titled “President Bola Tinubu meets CBN governor in Abuja” receives the Tinubu, CBN, and FCT Abuja tags. Related coverage from Punch, Vanguard, and Channels can join one story containing three publishers. A committed save invalidates the relevant cache scopes; a rolled-back save produces no invalidation or refresh task.

The phase includes the backend revalidation sender and its tests. The public news API is Phase 4, search is Phase 5, image processing/storage is Phase 6, the Next.js receiver and news pages are Phase 7, and admin routes/dashboard are Phase 8. Do not build those features as part of this plan.

## Existing implementation to build on

These historical observations describe the repository before Stage 3.1. The completion notes below describe the shared types/schema and the classification functions now implemented.

| Existing file or feature | Current behaviour | Phase 3 change |
|---|---|---|
| `backend/app/ingestion/pipeline.py` | Calls stages 1–4 and 6; has no stage 5 or 7 call | Add explicit classification and invalidation boundaries while retaining documented rejection, duplicate, and 304 exits |
| `ingestion/stages/validate.py` | Produces `ValidatedEntry`, including feed labels and flags | Reuse validated input; extract shared text/type definitions where needed |
| `services/articles.py` | Deduplicates, merges a default category on URL matches, saves an article into a new singleton cluster | Persist full classification and assign a matching cluster inside the save transaction |
| `models/categories.py`, `models/tags.py` | Categories, scoped mappings, tags, and aliases exist | Implement their service logic; review constraints and alias metadata |
| `models/articles.py` | Category/tag links, flags, visibility, and a trigram title index exist | Reuse them and preserve manual provenance |
| `models/stories.py` | `StoryCluster` and `ClusterDecision` exist | Implement candidate scoring, assignment, and aggregate maintenance |
| `seeds/tags.yaml`, `services/seed.py` | A seed dictionary exists; alias seeding currently strips and lowercases text | Review/extend the dictionary; make matching and seed normalisation consistent |
| `ingestion/retention.py` | Prunes articles and repairs some missing cluster leads | Recompute affected surviving clusters and invalidate after a real prune |
| `core/`, `tasks/` | No cache invalidation or revalidation modules | Add transaction-aware cache helpers and a thin task wrapper |
| `.github/workflows/ci.yml` | Runs pytest without PostgreSQL/Redis service setup | Ensure Phase 3 integration and clustering quality gates actually execute in CI |

The current pipeline and retention code commit outside the service layer in places. New work must follow the documented service-owned transaction boundary. Refactor the touched paths with regression tests instead of copying that pattern.

## Stage overview

| Stage | Deliverable | Depends on |
|---|---|---|
| 3.0 (complete) | Baseline, implementation contracts, and isolated test setup | Existing Phase 2 |
| 3.1 (implementation verified; D18 activation pending review) | Shared inputs, required data changes, and seed review drafts | 3.0 |
| 3.2 (verified) | Category resolution | 3.1 |
| 3.3 (verified) | Alias tagging and read-only ingestion stage 5 | 3.2 |
| 3.4 (verified) | Clustering candidates, scoring, and labelled fixtures | 3.3 |
| 3.5 (verified) | Atomic cluster assignment and article persistence | 3.4 |
| 3.6 (verified) | Cache scope versions and transaction hooks | 3.5 |
| 3.7 (verified; delivery disabled pending Phase 7) | Signed, debounced revalidation sender | 3.6 |
| 3.8 (verified) | Complete pipeline, duplicate updates, and retention integration | 3.7 |
| 3.9 (implemented; hosted acceptance pending) | Quality, concurrency, failure, and CI verification | 3.8 |
| 3.10 (handoff prepared; phase sign-off pending) | Documentation, final checks, and handoff | 3.9 |

**Current local verification:** 432 backend tests pass (173 integration, no skips), strict mypy passes on 64 files, and six import contracts are kept. See [the final handoff](docs/phase-3-handoff.md) for measured quality, process proof, contract checks, and outstanding hosted acceptance. Earlier checkpoint counts below are historical.

## Stage 3.0 — Establish the baseline and resolve implementation contracts

**Historical Stage 3.0 completion (2026-11-05):** 189 backend tests passed, including all 36 integration tests on disposable PostgreSQL/Redis; strict mypy passed on 48 files and all six import contracts passed. Backend/frontend quality checks, builds, and configured audit thresholds passed; frontend audit reported one moderate advisory. The transaction ownership map and seven decision outcomes are recorded in the [baseline handoff](docs/phase-3-stage-3.0-baseline.md) and [ADR 0002](docs/adr/0002-phase-3-implementation-contracts.md). Hosted CI and a fresh history secret scan were not claimed. Stage 3.1 followed this baseline; its current completion evidence is below.

The isolated runner was verified on success and on an intentional missing-test-path failure: it propagated pytest exit 4 and removed its uniquely named containers/network in both cases. No application feature code or migration was changed for Stage 3.0.

**Goal:** Know what works before changing it and settle decisions that otherwise force rework.

### Steps

1. Read `architecture.md` first, then `AGENTS.md` and this plan. Work from `main` on a `feat/phase-3-...` branch; use focused PRs for the stages below.
2. Run the existing unit/API suite, lint, types, and import contracts. Run the integration suite against a dedicated test PostgreSQL database and Redis database. Record results and skips rather than copying the documented 189-test checkpoint.
3. Inspect `tests/integration/conftest.py`: its fixtures truncate application tables. Never point test URLs at the development ingestion database or production. Apply migrations to the test database before testing.
4. Map the existing call path: task → scheduler lock → pipeline → validation/dedup/save services. Identify which function will own each commit after the refactor.
5. Record the following decisions in the implementation PR before writing dependent code. Use an ADR for significant design changes; if conventions conflict with architecture, follow AGENTS.md's stop-and-ask rule.

| Decision | Required outcome |
|---|---|
| Category limits and precedence | Preserve the feed default, then mapped labels, then keywords; choose deterministic tie-breaking for the documented 1–2 automatic categories. Clarify accumulated cross-feed categories and manual links without silently deleting them. |
| Short/ambiguous aliases | The architecture allows short acronyms such as CBN, but stored aliases are lowercase. Preserve explicit acronym eligibility rather than trying `isupper()` on stored aliases. Define persisted ambiguity metadata and the second-tag evidence rule. |
| Review persistence | `ReviewItem` is absent. Phase 3 needs durable clustering suggestions and relevant flags. Introduce only the minimal model/service needed by ingestion, consistent with §7b, and leave admin workflows to Phase 8b. |
| Unmapped labels | Define bounded storage for label observations so the future dashboard can report 30-day counts and samples. Avoid incrementing counts on every identical feed replay. |
| Visibility and story aggregates | Specify how held/hidden articles contribute to candidates, counts, scores, and lead selection. A future public story must never expose a held/hidden headline through its lead or counts. |
| Cache lifetimes | §10a lists a five-minute response-cache TTL but also a 60-second stale-data fallback. Resolve this discrepancy before claiming a freshness bound; document the Phase 4/7 consumer contract. |
| Internal HTTP transport | The configured revalidation target is private Docker networking, while publisher fetches reject private addresses. Document a narrowly scoped internal sender in `core/revalidate.py`; never weaken `safe_fetch` or add an arbitrary-URL escape hatch. Resolve any interpretation conflict with the “no direct httpx elsewhere” rule before implementing transport. |

The table above preserves the questions used for this stage. ADR 0002 resolves them; use that decision record for subsequent implementation. In particular, signing lives in `core/revalidate.py` and actual HTTP stays in `core/security.py`. ADR 0002 supersedes the old five-minute response TTL with a hard 60-second freshness contract.

**Done when:** The baseline is recorded, test isolation is understood, and the decisions needed by subsequent stages have explicit outcomes. Documentation drift is noted separately from implementation failures.

## Stage 3.1 — Prepare shared inputs, data, and seeds

**Stage 3.1 completion checkpoint (2026-11-05):** Shared primitive classification values, compatible text/type extraction, alias flags, review/observation models, strengthened mapping constraints, and migration `c31a001` were implemented. The seed loader rejects normalized identity conflicts and preserves existing editorial changes. Its checkpoint passed 222 tests (63 integration), mypy on 50 files, and six import contracts. Migration round trips and schema comparison passed. [Stage 3.1 evidence](docs/phase-3-stage-3.1.md) documents rollback behavior and the reviewable 69-tag expansion/14-alias annotations. The default dictionary stays at 81 tags pending D18 owner review. Stages 3.2–3.3 followed this checkpoint; current evidence is below.

**Goal:** Supply the later stages with clear typed inputs and any missing persistence.

**Primary files:** `core/text.py`, relevant `models/*.py`, `models/__init__.py`, `services/seed.py`, `seeds/tags.yaml`, and a new Alembic revision if needed.

### Steps

1. Define a typed classification result containing ordered category IDs with provenance, tag IDs with provenance, new flags, and unmapped labels. Keep it separate from database model instances.
2. Extract shared text normalisation to `core/text.py`. Reuse it for aliases, matching text, and mapping labels. Avoid changing existing canonical URLs or content hashes during this refactor; retain regression cases for current behaviour.
3. Place shared ingestion value types in a dependency-safe module if needed. Services should not need a circular import through the pipeline to consume a validated entry or classification result. Core value types must import no application layers.
4. Review existing tables before generating migrations. Do not recreate categories, tags, article links, story clusters, decisions, or the trigram index.
5. Add only the data approved in Stage 3.0: for example alias eligibility/ambiguity metadata, minimal review items, and bounded unmapped-label observations. Review global mapping uniqueness: nullable `scope_id` needs deliberate handling so duplicate global mappings cannot slip through.
6. Register new models in `models/__init__.py`. Write a new migration with a working downgrade; do not edit the existing initial migration. Include safe backfill/collision handling if alias normalisation changes existing data.
7. Review the existing tag dictionary against the architecture's roughly 150-tag target, including all 36 states plus FCT, people, organisations, and topics. Draft missing entries for the project owner's D18 review. Keep seed insertion idempotent and preserve database edits.

### Tests and completion

- Test accent, whitespace, punctuation, and case normalisation, including local names.
- Test normalized alias collisions and invalid mapping combinations.
- Test migration upgrade → downgrade → upgrade on a disposable PostgreSQL database.
- Run seed tests twice; no duplicate tags/aliases and no overwritten existing rows.
- Ensure new tables participate in integration-test cleanup.

**Done when:** Typed results, required schema, and seed behaviour are tested and ready for category/tag services.

## Stage 3.2 — Implement category resolution

**Completion (2026-11-05):** `services/categories.py` implements pure selection plus a two-query rule loader with scoped/ignored mappings, normalized slug fallback, literal title keywords, stable two-category selection, fallback flags, unmapped labels, and preserved manual provenance. Its 18 unit cases pass. A real-service test verifies two queries with 200 unknown labels. See the [Stages 3.2–3.3 report](docs/phase-3-stages-3.2-3.3.md).

**Goal:** Replace default-category-only behaviour with deterministic category selection.

**Primary files:** new `services/categories.py`; tests in `tests/unit/ingestion/` and `tests/integration/`.

### Steps

1. Implement a service that loads relevant categories, mappings, and keyword rules in bounded queries. Keep database access in the service layer.
2. Apply the feed default first. Resolve each normalized feed label using **feed → publisher → global** precedence.
3. Treat an explicit ignored mapping as a decision: do not fall through to a less-specific mapping. Follow the reviewed rule for labels matching a taxonomy slug when no explicit mapping exists.
4. Match plain category keywords/phrases against the title with word boundaries. Treat user-supplied characters literally; never execute regex supplied by an admin.
5. Deduplicate category IDs, apply the agreed automatic category limit and stable tie-breaker, and retain `feed`/`keyword` provenance.
6. If nothing matches, use `top-stories` and add `uncategorised`. Return unmapped-label observations for transactional persistence later; the classifier itself must not commit them.
7. Keep manual categories intact when these helpers are used on existing articles.

### Tests and completion

Cover default-only, each mapping scope, ignored mappings, slug fallback, keyword-only, multiple matches, duplicate labels, unknown labels, and Top Stories fallback. Prove that input ordering does not cause unstable category selection.

**Done when:** Category selection is separately tested and returns a typed result without committing article changes.

## Stage 3.3 — Implement alias tagging and ingestion stage 5

**Completion (2026-11-05):** `services/tags.py` implements active-tag alias matching, explicit acronym eligibility, independent ambiguity evidence, manual provenance, and an app-local committed-data dictionary. It reads `v:tag_dictionary`, reloads on version changes, and has a 60-second fallback age with Redis retry backoff. `ingestion/classifier.py` composes read-only Stage 5 and is exported through the stage package. The combined targeted unit check passed 36 tests; the full backend suite passed 261 (66 integration), mypy on 54 files, and six import contracts. D18 review, version-writing hooks (3.6), and pipeline/persistence wiring (3.5/3.8) remain separate. See the [implementation evidence](docs/phase-3-stages-3.2-3.3.md).

**Goal:** Classify an entry with categories and entity tags using one explicit stage function.

**Primary files:** new `services/tags.py`, `ingestion/classifier.py`, optionally a thin `ingestion/stages/classify.py` entry point, and `tests/unit/ingestion/test_stage5_classify.py`.

### Steps

1. Load active tags and eligible aliases. Match against normalized title plus summary, using the same normalization as the dictionary.
2. Use literal whole-word/phrase matching. Deduplicate tags when multiple aliases match the same tag. Record automatic tags as `alias_match`.
3. Apply the reviewed short-alias and ambiguity rules. An ambiguous alias must have the required independent tag evidence; two ambiguous matches must not accidentally validate each other.
4. Preserve manual tag links and their provenance. Document how future explicit manual exclusions will be represented; do not claim negative editorial overrides are stored by the existing association table.
5. Keep the dictionary in memory per worker/app, behind a loader that can later compare a Redis dictionary version. Stage 3.6 supplies that version; retain a bounded fallback refresh so an outage cannot freeze the dictionary forever.
6. Implement `classify_entry(...)` as the plain-function stage 5 boundary. It calls category/tag services and returns the combined typed result; it does not save an article or commit.

### Tests and completion

- “President Bola Tinubu meets CBN governor in Abuja” includes `bola-tinubu`, `cbn`, and `fct-abuja`.
- “Credo” never matches an “Edo” token; separately test the agreed short-alias eligibility rule.
- Cover summary-only matches, accents, punctuation, repeated aliases, inactive tags, acronyms, ambiguity, and manual provenance.
- Verify the same normalized entry produces the same result for RSS and sitemap sources.

**Done when:** Stage 5 has its own tests and no branch depends on source type.

## Stage 3.4 — Implement clustering candidates and scoring

**Stage 3.4 completion checkpoint (2026-11-05):** Read-only PostgreSQL candidate selection and deterministic weighted scoring are implemented. The 300 real-headline pairs use article/event-disjoint development and holdout splits. Current thresholds are join 0.30 and suggestion 0.25, selected on development without changing the 0.6/0.4 weights. Development precision/recall is 0.9483/0.7333; the corrected held-out regression is 0.9231/0.8571. The initial failed holdout and subsequent seed-default fixture correction are disclosed in [Stage 3.4 evidence](docs/phase-3-stage-3.4.md); labels were unchanged. All 302 backend tests pass (93 integration), mypy passes on 55 files, and six import contracts pass. The actual candidate query was profiled over 6,020 rows and uses existing publication/tag indexes. Atomic assignment remains Stage 3.5; pipeline wiring remains Stage 3.8.

**Goal:** Decide which existing story, if any, is a reasonable match before adding persistence complexity.

**Primary files:** new `services/clustering.py`, configuration in `config.py`, `tests/fixtures/clustering/labelled.yaml`, and `tests/integration/test_clustering_quality.py`.

### Steps

1. Create the labelled fixture set early: approximately 300 real Nigerian headline pairs, with publisher, time, categories/tags, expected same/different-story label, and provenance. Collect/review fixtures separately; tests must never fetch live headlines.
2. Include hard negatives: the same people discussing different events, recurring Lagos floods, generic headlines, and similar events outside the time window. Keep a held-out evaluation portion separate from threshold tuning.
3. Query candidate articles from other publishers within **±36 hours**, excluding locked clusters. Require a shared primary category or at least two common tags, following the visibility policy from Stage 3.0.
4. Use PostgreSQL trigram similarity for normalized titles. Compute tag Jaccard as intersection size divided by union size; define empty union as zero.
5. Calculate `0.6 * title_similarity + 0.4 * tag_jaccard`. Start with the documented join threshold **0.45** and suggestion band **0.35 <= score < 0.45**.
6. Return an assignment proposal, not a committed mutation. Define stable tie-breaking, such as score followed by candidate ID. Keep queries selective and inspect PostgreSQL query plans against representative fixture data.
7. Put quality-gated weights, thresholds, time windows, and score half-life in `config.py`. They are not ordinary dashboard-editable operational settings.

### Tests and completion

Test candidate exclusions, exact window boundaries, no tags, matching categories, tag overlap, score boundaries, and deterministic ties. The quality test must calculate precision and recall from actual assignment decisions, including candidate filtering, rather than testing a second implementation of the formula.

**Done when:** Candidate/scoring tests pass and the labelled evaluation reports its measurements. If the required precision/recall gate fails, improve the implementation or reviewed configuration; do not relabel failures merely to pass.

## Stage 3.5 — Make save and story assignment atomic

**Stage 3.5 completion checkpoint (2026-11-06):** Explicit classification now enables advisory-locked assignment and atomic persistence of article links, flags, pending images, observations, reviews, and public story aggregates. URL/GUID races recover only their named uniqueness constraints; other failures roll back and propagate. Two independent PostgreSQL connections verify actual lock blocking for related and identical articles. Locked manual leads, public eligibility, deterministic ties, review boundaries, shared images, and post-write/commit failures are covered. All 334 backend tests pass (119 integration), mypy passes on 57 files, and six import contracts pass. [Stage 3.5 evidence](docs/phase-3-stage-3.5.md) records the contracts and measurements. Existing pipeline callers retain singleton assignment until Stage 3.8; cache hooks and refresh remain Stages 3.6–3.7.

**Goal:** Persist a classified article and its cluster consistently, including concurrent ingestion.

**Primary files:** `services/articles.py`, new `services/stories.py`, `ingestion/stages/save.py`, minimal `services/reviews.py`, and integration tests.

### Steps

1. Extend the save service to accept the classification result. Keep the existing ingestion-stage entry point so callers and stage tests have a clear boundary.
2. Acquire the fixed-key PostgreSQL **transaction-scoped advisory lock before reading clustering candidates**. Keep it through assignment and commit. Never perform HTTP calls while holding it.
3. Join the best eligible cluster or create a singleton. Respect the article's non-null cluster FK and the lead-article circular reference: flush in a safe order without leaving temporary orphan clusters behind.
4. Save article fields, category/tag links, flags, review items, pending-image registration, and story assignment in one transaction. Preserve existing hold flags and URL/GUID uniqueness.
5. Recompute affected aggregates through a reusable story service: article count, distinct publisher count, earliest/latest relevant timestamps, primary category, lead article, and score. Use deterministic quality/tie rules consistent with §8a.
6. Compute score using `publisher_count ** 0.8 * 2 ** (-age_hours / 6)`, with an injected reference time for tests and non-negative age. Document how Phase 4 will keep recency ranking current; a stored score does not decay by itself.
7. Persist grey-zone suggestions idempotently. Honour existing distinct-pair decisions when suggesting, canonicalize pair order, and raise large-cluster review items for more than 15 articles or a span over 48 hours.
8. Never automatically add to or rearrange a locked cluster. Preserve manual choices when recomputing necessary metadata; explicitly test this distinction.
9. Handle uniqueness conflicts narrowly. A concurrent duplicate should return the existing article and leave no extra image, cluster, flag, or link. Do not label every `IntegrityError` as a duplicate; unexpected failures need logging and correct rollback.
10. Keep commits in the owning service. Nested helpers flush as needed and do not independently commit the outer transaction.

### Tests and completion

- Related Punch, Vanguard, and Channels articles form one cluster with `publisher_count == 3`.
- An unrelated Punch article forms another story; same-publisher duplicates remain deduplication's responsibility.
- Two independent database connections ingest related articles concurrently and produce one cluster. Use synchronization barriers and bounded timeouts, not arbitrary sleeps.
- A failure after link/cluster creation rolls back the entire article mutation and leaves the session usable for the next entry.
- Locked clusters, distinct decisions, held content, shared images, and repeat suggestions behave as specified.

**Done when:** Stage 6 passes real PostgreSQL integration tests, including concurrency and rollback cases.

## Stage 3.6 — Implement cache versions and after-commit hooks

**Completion (2026-11-06):** Scalar scope versions and transaction-local intent now publish only after successful outer commit. Savepoint rollback, failed flush/commit, close/reuse, app lifecycle, and Redis/dispatcher failure are covered. Opaque version identities include runtime Redis identity, generation, epochs, and counters to survive reset/eviction/restart safely. Article saves capture affected member scopes before commit; Tag/TagAlias ORM mutations and seed additions use the existing dictionary protocol. The post-commit path performs no SQL. See [verification and contracts](docs/phase-3-stages-3.6-3.7.md).

**Goal:** Invalidate only committed changes, without importing business layers into core.

**Primary files:** new `core/cache.py`, initialization in `extensions.py` or `__init__.py`, and cache unit/integration tests.

### Steps

1. Define scope values for `global`, `category:<slug>`, `tag:<slug>`, `publisher:<slug>`, and `story:<id>`. Services resolve models to these plain values; core must never query models.
2. Implement version reads and atomic increments using the existing app-owned Redis client. Avoid `KEYS`/`SCAN` or deletion storms. Document missing-key/restart behaviour so a reset version cannot accidentally revive an old downstream cache entry.
3. Implement the required `invalidate_after_commit(scopes)` entry point. Record deduplicated pending scopes on the current SQLAlchemy session/transaction. Register it during stage 6 before the service commits; execute its effects only after the successful outer commit.
4. Treat savepoints explicitly: releasing a nested savepoint must not publish invalidation. Rolling one back must discard its scopes while preserving changes from a still-valid outer transaction. An outer rollback clears everything.
5. Install listeners once per intended lifecycle. Test repeated app creation and session reuse; stale pending callbacks must never leak into the next transaction or another app.
6. After commit, increment versions and pass affected frontend tags to an injected dispatcher. Register task dispatch at application composition time; core, services, and ingestion must not import `tasks/`.
7. Log Redis/dispatch failures without undoing an already committed article or reporting that it failed to save. No database queries should be needed inside the post-commit callback; capture the required scalar values beforehand.
8. Publish committed tag/alias changes to the existing Stage 3.3 reader protocol, `v:tag_dictionary`. Increment it only after a committed dictionary mutation, including applicable seed additions. Reuse this key instead of creating a second dictionary-version namespace; preserve the loader's bounded-age fallback.

### Tests and completion

Cover commit, outer rollback, nested success, nested rollback, failed flush/commit, duplicate scope registration, listener registration, and session reuse. Verify exact affected scope increments against real Redis. Simulate Redis failure and assert that committed articles remain saved.

**Done when:** Nothing publishes on savepoint release or rollback, and successful article commits invalidate precisely their affected scopes.

## Stage 3.7 — Add signed, debounced revalidation

**Completion (2026-11-06):** Exact-byte HMAC signing and bounded fixed-origin HTTP are implemented with a thin Celery wrapper. Redis tracks per-tag revisions, ten-second debounce/cooldown, bounded batches, owner leases, retry budgets, and lost-publication/worker recovery. Tests cover concurrent producers/consumers and arrivals during delivery with mocked HTTP and real Redis/PostgreSQL. `.env.example` documents validated configuration; delivery and recovery scheduling default to disabled pending the Phase 7 receiver. Full pipeline integration remains Stage 3.8 and real cross-process broker/hosted CI verification remains Stage 3.9. See [verification and protocol](docs/phase-3-stages-3.6-3.7.md).

**Goal:** Prepare the backend to refresh tagged Next.js data without sending one request per article.

**Primary files:** new `core/revalidate.py`, a plain-function orchestration service such as `services/revalidation.py`, thin `tasks/revalidate.py`, `config.py`, `.env.example`, and task registration.

### Steps

1. Define the internal sender contract: fixed configured endpoint `/internal/revalidate`, sorted unique tag list, timestamp, exact serialized bytes to sign, and signature headers. Never accept a destination URL from a feed or request payload.
2. Use the shared secret from configuration to HMAC-sign the timestamp and exact request body. Document that the Phase 7 receiver must use constant-time verification and reject tampering and timestamps outside the 60-second acceptance window, including excessive future skew.
3. Implement the reviewed internal transport policy from Stage 3.0. Disable redirects, use bounded timeouts/body sizes, and never reuse its private-host permission for publisher fetching. Do not log secrets or signatures.
4. Deduplicate/debounce across workers with Redis, per affected tag, for **10 seconds**. Accumulate pending tags and send after the window so the request includes later commits in the burst; an immediate send followed by suppression can leave a page stale.
5. Make pending-set and lock transitions atomic. Define lock ownership and retry behaviour so a worker crash or failed enqueue does not suppress refresh forever. Preserve tags arriving while a batch is being sent.
6. Keep retry/debounce/HTTP logic in plain functions. The Celery task accepts primitive values, calls the service, and logs the outcome. Add its module to `CELERY_TASK_MODULES`.
7. Route the task to a queue the worker consumes. The current worker consumes `celery` as its default queue; do not accidentally publish to an unconsumed queue named `default`.
8. Add placeholder configuration to `.env.example`, validate required settings when enabled, and keep the sender explicitly disabled until the Phase 7 receiver is available. Cache version bumps must still run while HTTP delivery is disabled.

### Tests and completion

Use fixed time, mocked HTTP, and real Redis where atomic concurrency matters. Verify signed bytes, tag union, a 30-article burst, separate tags, multiple workers, broker/HTTP failures, retries, disabled delivery, and events arriving near the window boundary. Test expiry/signature expectations as a protocol contract; full receiver/security tests belong to Phase 7.

**Done when:** A burst causes at most one successful revalidation request per affected tag in its 10-second debounce window, while pending later changes remain deliverable. Failure is bounded and observable, with no rollback of committed news.

## Stage 3.8 — Wire the complete pipeline and existing mutations

**Completion (implemented 2026-11-07; verified 2026-11-08):** The pipeline now classifies new entries and URL duplicates, passes the separate Stage 7 registrar into atomic saves, and delegates feed/run/rejection transactions to services. URL merges and named uniqueness recovery preserve manual provenance and refresh only changed dependencies. Entry failures are isolated, counted separately, and retain validators for retry. Retention is service-owned, repairs all affected public stories under the same advisory lock, prunes daily label observations, and provides a SELECT-only dry run. Auto-disable repairs public aggregates too. All 423 backend tests pass (172 integration), strict mypy passes on 64 files, and six import contracts are kept. See [the contracts and verification](docs/phase-3-stage-3.8.md). Real cross-process broker testing and hosted integration CI remain Stage 3.9.

**Goal:** Make the new functions work together without regressing Phase 2.

**Primary files:** `ingestion/pipeline.py`, `services/articles.py`, `services/publishers.py`, a separate stage 7 function, and retention service/orchestration files.

### Steps

1. Give each ingestion stage a clear callable/test boundary. The normal new-entry path is validate → dedup → classify → save/cluster → post-commit invalidate/refresh. Prepare stage 7 work inside the save transaction so it cannot be lost between a commit and later registration.
2. Preserve documented exits: 304 ends the fetch; validation rejection records its reason; an unchanged duplicate does not create a new article. Stages 3–7 must not inspect `source_type`.
3. Handle duplicate metadata updates explicitly. Reuse classification services when a URL duplicate can add categories/tags, preserve manual provenance and level-1/level-3 dedup rules, and commit through a service. If metadata changes, recompute affected story data and register invalidation; an unchanged duplicate has no such side effects.
4. Cover the race where stage 4 sees no duplicate but stage 6 encounters a uniqueness conflict. Apply the agreed category/tag merge policy there too, without creating another article or cluster.
5. Move touched fetch-run/feed-state/rejection commits into service operations so the pipeline orchestrates rather than owns transactions. Preserve backoff, approval checks, per-feed locking, and failure isolation.
6. Isolate an entry's classification/persistence failure from the next entry, with structured diagnostics and accurate counters. A database failure is not automatically a duplicate or a stage 3 content rejection.
7. Update retention to collect affected cluster IDs before deleting articles. Recompute surviving clusters even when their lead survived, including publisher count and score, and register `global` invalidation once after a committed prune. Refresh affected frontend tags as required by the agreed consumer dependencies.
8. Preserve zero externally visible effects for retention dry run: no version increments, no dictionary changes, and no task dispatch. Keep service ownership of the real prune transaction.
9. Retain pending image registration only. Image processing dispatch remains Phase 6; do not enqueue a task that does not exist.

### Tests and completion

Extend fixture-based RSS and sitemap pipeline tests. Ingest each fixture twice, verify categories/tags/cluster state, then verify unchanged replay creates no new rows or refresh work. Cover duplicate-category changes, held entries, rejected entries, 304, fetch failure, classification failure, save failure, and stage 7 outage. Test retention deleting a non-lead article as well as a lead article.

**Done when:** All seven stage boundaries are represented and tested, and existing scheduler, backoff, deduplication, and retention guarantees remain intact.

## Stage 3.9 — Enforce quality and integration gates in CI

**Implementation (2026-11-08):** The dedicated PostgreSQL 16/Redis 7 job initializes extensions, applies migrations, and requires all acceptance cases without skipped/expected-failure gates. JUnit and development/holdout/process JSON evidence are published as workflow artifacts. A real Redis broker and two spawned Celery workers verify 30 article commits produce one signed refresh observing all committed rows. Seven negative guard tests reject false-green configurations. Bash/PowerShell runners use disposable services, and `make ci` includes integration. Local results are in the [handoff](docs/phase-3-handoff.md). The hosted completion criterion below remains pending because this checkout has no Git remote/PR.

**Goal:** Make the acceptance criteria repeatable for every PR.

**Primary files:** `.github/workflows/ci.yml`, integration fixtures, clustering/cache/revalidation tests, and `backend/pyproject.toml` only if test configuration needs updating.

### Steps

1. Add a PostgreSQL 16 and Redis integration job. Initialize the required PostgreSQL extensions, apply migrations, and provide both `TEST_DATABASE_URL` and `TEST_REDIS_URL`; the existing test collection hook skips integration tests unless both exist.
2. Run all relevant integration tests, including clustering quality, concurrent assignment, nested-transaction invalidation, retention, and distributed debounce. Ensure the job fails if those gates are skipped rather than silently reporting green.
3. Report clustering **precision >= 0.90** and **recall >= 0.70**, along with false positives/negatives. The CI test must use the real implementation and held-out fixtures.
4. Test a real post-commit asynchronous dispatch boundary. Eager Celery unit tests alone cannot prove cross-process debounce or that a worker sees committed data.
5. Keep publisher and revalidation HTTP mocked; local PostgreSQL/Redis connections are the intended integration dependencies. Do not introduce live publisher calls into CI.
6. Run the existing lint, strict mypy, six import contracts, security checks, frontend checks, and contract drift checks. Fix architectural violations instead of adding unexplained suppressions.

### Required acceptance matrix

| Requirement | Evidence |
|---|---|
| Tinubu, CBN, and Abuja tagging | Stage 5 test using the documented example |
| Whole-word alias matching | Boundary/short-alias tests, including Credo/Edo |
| Precision >= 0.90; recall >= 0.70 | Labelled real-headline quality test in CI |
| Three outlets share one story | PostgreSQL assignment integration test |
| Unrelated coverage stays separate | Negative assignment tests |
| Two simultaneous workers create one cluster | Independent-connection concurrency test |
| Locked cluster is unchanged by automatic assignment | Lock exclusion and aggregate-policy tests |
| Cache changes only after outer commit | Real PostgreSQL/Redis commit, rollback, and savepoint tests |
| Thirty articles do not create thirty refresh requests | Distributed debounce test with controlled time |
| Phase 2 behaviour still works | Existing fixture pipeline, dedup, scheduler, and retention suite |

**Done when:** Required gates execute and pass in hosted CI, with test counts and measurements attached to the PR.

**Local evidence (2026-11-08):** all 432 tests pass with mandatory gates enabled,
including 173 integration cases, quality precision/recall gates, real cross-process
dispatch, and migration round trips. Workflow lint, security scans/audits,
frontend checks, and contract drift checks pass. This does not supersede the
hosted completion criterion: no remote, PR, or hosted run is configured here.

## Stage 3.10 — Document and hand off

**Handoff prepared (2026-11-08):** Current configuration, migration/provenance/scoring/cache/dictionary/signing contracts, acceptance evidence, fixture limitations, and local checks are recorded in the [Phase 3 handoff](docs/phase-3-handoff.md). A cold-process regression also protects reproducible OpenAPI generation. Existing ingested data and inactive D18 drafts remain intact; no Phase 4 endpoint or receiver was added. First green hosted CI and owner phase sign-off remain explicit prerequisites before Phase 4.

### Steps

1. Update this file with completed stages, PR references, actual verification results, and any remaining limitations.
2. Update `architecture.md`, `AGENTS.md`, and `README.md` so the current checkpoint agrees. Preserve historical evidence but label it as historical. Never mark Phase 3 complete from an old test count.
3. Document the new configuration, migration steps, classification provenance, cluster scoring policy, cache scope format, dictionary reload behaviour, and revalidation protocol/enablement instructions.
4. Leave existing ingested data intact. Phase 3 primarily changes subsequent ingestion; do not silently reclassify or recluster the whole database. Any historical backfill must be a separately scoped, bounded, restartable operation that respects manual edits and locked clusters.
5. If any API schema or route changes despite the backend-focused scope, regenerate `docs/openapi/v1.json` and frontend types. Otherwise verify that the existing artifacts do not drift.
6. Complete the repository's full CI checks and request phase sign-off before starting Phase 4, as required by architecture §15.

**Done when:** The acceptance matrix is green, migrations round-trip, docs describe the actual implementation, and the handoff clearly distinguishes the tested sender from the future Next.js receiver.

## Commands for the developer

Stage 3.0 adds an isolated Windows runner. From the repository root, with the backend dev image available, use `./infra/scripts/test-backend.ps1` to apply migrations and run all tests against newly created test-only services. It returns pytest's status and cleans up its generated Compose project. The manual commands below require the same dedicated-test-service discipline.

Run these from `backend/` with its Python environment activated:

```powershell
python -m pytest -m "not integration"
python -m ruff check .
python -m ruff format --check .
python -m mypy app
lint-imports
```

Before integration testing, provision a **disposable test database** and a dedicated Redis test database. Set `TEST_DATABASE_URL` and `TEST_REDIS_URL` to those services; do not paste real credentials into documentation. Set `APP_ENV=testing` when applying migrations so `flask db upgrade` targets the test database, and remove that override when returning to normal development.

```powershell
# Both test URLs must already be set in this shell.
$env:APP_ENV = "testing"
flask --app wsgi db upgrade
python -m pytest -m integration
Remove-Item Env:APP_ENV
```

After the proposed test modules exist, use targeted checks while developing:

```powershell
python -m pytest tests/unit/ingestion/test_stage5_classify.py
python -m pytest tests/integration/test_clustering_quality.py -m integration
python -m pytest tests/integration -m integration -k "clustering or cache or revalidat or pipeline or retention"
```

Container alternative, from the repository root with both test URLs exported and reachable **from containers**:

```powershell
docker compose run --rm -e APP_ENV=testing -e TEST_DATABASE_URL -e TEST_REDIS_URL api flask --app wsgi db upgrade
docker compose run --rm -e TEST_DATABASE_URL -e TEST_REDIS_URL api pytest -m integration
```

Use `make ci` for the final aggregate, or the Windows equivalents documented in AGENTS.md. Run the explicit integration suite as well; a successful aggregate with skipped integration tests is insufficient. No new dependency manager, SQLite shim, or live-network test is needed for this phase.

## Suggested PR sequence

| PR | Scope | Review focus |
|---|---|---|
| 1 | Stages 3.0–3.1 | Decisions, migration safety, normalized inputs and seeds |
| 2 | Stages 3.2–3.3 | Category precedence, alias precision, manual provenance |
| 3 | Stages 3.4–3.5 | Real quality fixtures, advisory lock, atomic persistence |
| 4 | Stage 3.6 | Outer-transaction semantics, rollback and Redis failure |
| 5 | Stage 3.7 | Internal transport, signatures, distributed debounce |
| 6 | Stage 3.8 | Pipeline regressions, duplicate updates, retention |
| 7 | Stages 3.9–3.10 | Hosted gates, measured quality, documentation and handoff |

Keep the baseline suite green in each PR. Add integration CI as soon as its first dependent tests are introduced, then complete its coverage in Stage 3.9. Intermediate PRs may add tested helpers before pipeline activation; Phase 3 is complete only after all stages are wired and verified together.
