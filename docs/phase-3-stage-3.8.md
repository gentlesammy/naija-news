# Stage 3.8 — Complete ingestion and maintenance integration

Implemented: 2026-11-07; final verification: 2026-11-08. This stage activates classification/clustering in the pipeline,
adds explicit duplicate metadata persistence, and integrates retention and feed
auto-disable with story maintenance and post-commit refresh. It builds on
[ADR 0002](adr/0002-phase-3-implementation-contracts.md) and the
[Stages 3.6–3.7 protocol](phase-3-stages-3.6-3.7.md).

No dependency, database schema, seed activation, or public API contract changes
are required. D18 seed review remains pending. Refresh delivery stays disabled
until the Phase 7 receiver and external denial of `/internal/*` exist. Image
registration remains pending metadata only; no unimplemented image task is sent.
Hosted integration CI and a real cross-process broker test remain Stage 3.9.

## Seven stage boundaries

`ingestion.pipeline.run_pipeline` orchestrates plain stage functions and delegates
all queries/writes/commits to services. Source-type dispatch occurs only through
Stage 2's adapter selection; Stages 3–7 do not branch on source type.

| Stage | Boundary and behavior |
|---|---|
| 1 | `fetch_source`; SSRF-guarded conditional GET; 304 and fetch errors terminate the run |
| 2 | `parse_source`; RSS/sitemap adapters produce the shared raw entry values |
| 3 | `validate_entry`; content rejections are persisted through `record_rejection` |
| 4 | `check_duplicate`; read-only lookup without implicit autoflush |
| 5 | `classify_entry`; selected categories/tags plus flags/observations, preserving explicitly loaded manual assignments |
| 6 | `save_article`; owns assignment lock, article/link/story writes, outer commit/rollback, and uniqueness recovery |
| 7 | `prepare_refresh`; registers scalar scope intent inside Stage 6's transaction; existing core listeners publish only after successful outer commit |

The pipeline passes the separate Stage 7 callable into the save service. Registering
after `save_article` returns would miss the commit; publishing during registration
would expose rolled-back work. The registrar only records intent. Direct service
callers retain the existing core registrar by default.

`services.cache_scopes.cluster_scopes` supplies all affected cluster-member
dependencies before commit, including categories/tags/publishers whose displayed
lead/count could change. It is shared by saves, retention, and feed auto-disable.

## Duplicate policy and races

Stage 4 no longer mutates category links. Existing level-1 GUID and level-3
same-publisher content-hash skips stop processing the entry without classification
or refresh. Level 3 retains its 72-hour and generic/short-title exclusions.

A URL match proceeds through classification and service-owned persistence.
Category/tag links are additive, so cross-feed categories may exceed the
per-classification two-category cap. Manual links are never removed or demoted;
feed category provenance can replace keyword provenance. Automated duplicate
handling does not replace the saved headline, visibility, flags, image, or story
membership. Manual negative exclusions still need later editorial storage.

When a URL duplicate changes links, the owning service recomputes public story
metadata and registers affected scopes before committing. With no link change,
there is no aggregate rewrite or refresh. Daily unmapped-label observations use
the existing idempotent article/label/day key and do not invalidate public lists.

The same merge function handles a duplicate first discovered under the save lock
and a named article uniqueness violation. Failed attempted inserts, temporary
clusters, images, and associations roll back before recovery. Recovery reacquires
the advisory lock and reloads the winning article; non-article integrity failures
continue to propagate. A late GUID collision keeps its level-1 skip semantics.

## Feed state and failure isolation

`services.publishers` owns fetch-run creation/finalization, rejection persistence,
feed validators, backoff, and failure counts. The pipeline has no session commits
or model queries. Existing per-feed Redis locking and scheduling stay in place.

Each entry has an isolated classification/save boundary. Unexpected validation,
deduplication, classification, rejection-write, or persistence failures roll back
that entry's transaction and processing continues. They count as `items_failed`,
not duplicates or content rejections. Diagnostics contain feed/run IDs, entry
index, stage, and exception class. The pipeline does not log raw entry bodies or
exception messages in these diagnostics.

`PipelineResult`, the thin Celery result, and CLI output expose the additive
`items_failed` count. FetchRun retains its existing schema: `items_seen` and
`items_new` stay accurate, and its error records `entry_failures:<count>` for a
partial run. A partial run has `status=error`, triggers backoff, and retains the
previous ETag/Last-Modified so an unprocessed item can be retried. Already committed
articles remain saved; replay skips or idempotently merges them. Content rejection
alone does not fail a run. Parse and fetch failures still fail the whole run.

Twenty consecutive failures auto-disable the feed for both parse and fetch/entry
failure paths. Because that changes public eligibility, finalization takes the
same advisory lock before feed row locks, repairs affected stories, and invalidates
member scopes after commit. Normal finalization uses the same lock ordering.
All membership/eligibility writers require PostgreSQL READ COMMITTED.

Redis/version/dispatcher failure after commit remains best-effort and does not
increment entry failures or undo committed news. The Phase 4/7 hard 60-second
freshness contract remains the backstop; no durable outbox guarantee is added.

## Retention ownership and preview

`services.retention.prune_expired_data` owns the real prune transaction. The old
`ingestion.retention` import remains a compatibility wrapper for CLI/tasks.
Retention requires a clean owning session, positive periods/batch size, and an
aware reference time. Real pruning takes the shared assignment lock before reads
and deletes rows in bounded batches within one transaction.

Before deleting articles, it captures affected cluster IDs and all their member
scopes. It also captures stories containing surviving `duplicate_of_id` references
to deleted originals: PostgreSQL's SET NULL can make those articles eligible.
Every affected surviving cluster is recomputed even if its lead survives. Valid
locked manual leads and membership are preserved; deleted/ineligible leads are
repaired. Empty clusters and orphan image records are pruned. Fetch/rejection logs
and daily label observations older than 30 days are removed in bounded batches.
The result additionally reports `observations_pruned`.

Affected scopes register once for the whole transaction, so `global` increments
once and removed-member/deleted-story tags remain refreshable. A no-op/log-only
run creates no public invalidation. Failure rolls back both rows and pending
intent. Audit logs and media storage are not touched.

Dry run is SELECT-only: it counts expired articles and the clusters/images that
would be orphaned after deletion without writing, taking the assignment lock,
registering cache intent, dispatching, or committing. It leaves the caller's read
transaction open; a later service operation can reuse it. Its counts are a preview,
not a reservation against concurrent writes.

## Verification

The first targeted integration/assignment regression run passed 63 tests. It
covered both adapters twice, classified clustering across three outlets, entry
failure isolation, refresh outage, normal/late URL duplicate merges, retention
repair, SELECT-only dry run, observations, rollback, and the existing independent
connection assignment races. Additional final cases cover manual-provenance
pipeline merges, held entries, approval skips, content skips, and parse auto-disable.

| Check | Final result |
|---|---|
| Full isolated backend suite | **423 passed**, including **172 integration**, no skips; 449.27 seconds |
| Ruff lint / format | Pass; 123 files formatted |
| Strict mypy | Pass; 64 application files |
| Import contracts | Six kept, none broken |
| Bandit | Pass |
| Backend dependency audit | No known vulnerabilities |
| Frontend lint / types / formatting | Pass |
| Frontend unit tests / production build | Two tests pass; build passes |
| Frontend high-severity audit threshold | Pass; one existing moderate advisory |
| Git whitespace checks | Pass for tracked and new files |

There are 22 new integration cases. The 24 warnings are the existing Alembic
`get_engine()` deprecation warnings. HTTP is mocked; PostgreSQL and Redis are real,
uniquely named disposable services. The runner exits successfully and removes its
test containers/network. Development database volumes are not used. A fresh
Git-history secret scan is not claimed.

No public route/schema changes require OpenAPI/type regeneration. The unchanged
300-pair quality fixture and existing thresholds are retained. Hosted CI and the
real cross-process dispatch gate remain Stage 3.9; no production rollout is claimed.
