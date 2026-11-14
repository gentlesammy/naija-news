# Milestone 6 — Category icons and publisher-image retirement

> **Status (2026-11-14):** Stages 6.0–6.7 are implemented locally; see [verification](docs/phase-6-verification.md), [baseline](docs/phase-6-stage-6.0.md) and [handoff](docs/phase-6-handoff.md). Migration c650001 follows c510001. Runtime delivery and final acceptance remain separate: browser visual review, hosted CI and owner sign-off are pending as recorded.
> **Owner direction:** Replace publisher images with the first two letters of the category name. [ADR 0011](docs/adr/0011-category-icons-replace-publisher-images.md) records the replacement of the former image-proxy phase.
> **Guidance:** [architecture.md](architecture.md), [AGENTS.md](AGENTS.md), [README.md](README.md), and the stage structure in [milestone4_plan.md](milestone4_plan.md).
> **Acceptance:** [Phase 5 handoff](docs/phase-5-handoff.md) records local correctness, failed performance and pending sign-off. Earlier Phase 3/4 obligations remain open. GitHub remote and hosted CI execution are not set up; workflow files and local runners already exist. Planning does not waive those gates or authorize a push.

## What this phase delivers

An article in Politics displays **PO** in a compact styled icon instead of a publisher
thumbnail. Business displays **BU**, Sports **SP**. These are rendered letters, not
downloaded or generated image files. Web and future mobile clients follow the same
documented category-selection and letter rules.

The backend stops collecting unused publisher-image metadata and stops using image
presence as a lead-selection preference. Existing v1 responses retain `image: null`.
New public pages remain Phase 7; this phase supplies a reusable component and its
contract. There is no media download task, image upload endpoint, S3/CloudFront media
provisioning, MinIO service, Pillow/boto3 dependency or image-processing benchmark.
Production backups and unrelated AWS deployment work remain in their later phase.

## Existing implementation to build on

| Existing foundation | Observed behavior | Planned change |
|---|---|---|
| `models/media.py`, `models/articles.py` | Image rows and nullable article FK exist | Retire only after all consumers are removed |
| `services/articles.py::_register_image` | Hashes source URLs and registers pending images inside save | Stop registration and new image association |
| Ingestion adapters/core entry values | Extract and carry image candidates | Remove the unused data path without changing seven-stage ingestion |
| `services/public_queries.py` | Article image is always null; categories are ordered; lead selection considers image presence | Keep null compatibility; remove image-based preferences |
| `services/stories.py` and clustering fixtures | Existing automatic/manual lead and quality contracts | Audit every image-dependent choice; preserve locks and quality gates |
| `services/retention.py` | Deletes orphan image metadata; dry run is SELECT-only | Remove obsolete accounting/queries when storage schema is retired |
| `schemas/public.py`, `schemas/articles.py` | `NullImage` promises future Phase 6 media | Keep null field, update its description and generated contracts |
| `config.py`, Compose worker queues | Media/image route names exist, but no processing service/task | Remove unused queue configuration after checking actual task consumers |
| Frontend generated API types, Vitest | Health shell and shared client exist | Add pure icon helper and accessible reusable component |
| `services/storage.py`, `services/media.py`, `tasks/media.py` | Absent in inspected checkout | Do not introduce the canceled pipeline |

Historical plans and evidence remain historical. Future implementations must verify
these observations against the checkout they actually modify.

## Stage overview and dependencies

| Stage | Deliverable | Depends on |
|---|---|---|
| 6.0 | Baseline, category contract and retirement inventory | Owner direction; explicit disposition of prior phase gates |
| 6.1 | Stop new image metadata and preserve API compatibility | 6.0 |
| 6.2 | Remove image-dependent lead selection and dormant runtime wiring | 6.1 |
| 6.3 | Deterministic category selection and two-letter helper | 6.0 |
| 6.4 | Accessible category icon component | 6.3 |
| 6.5 | Retire legacy image schema and retention paths | 6.1–6.2 |
| 6.6 | Full local correctness, contracts and visual acceptance | 6.1–6.5 |
| 6.7 | Consumer/operator handoff and acceptance ledger | 6.6 evidence, including failures |

Each stage has its own tests and evidence. Do not defer tests until 6.6. The owner's
subsequent request to implement Milestone 6 authorizes the local implementation while
earlier named gates remain open; it does not grant phase sign-off. Work on a feature
branch and preserve unrelated changes.

## Stage 6.0 — Establish the baseline and settle the icon contract

**Goal:** Make retirement and icon behavior explicit before changing runtime code.

**Primary files:** This plan, ADR 0011, repository guidance, proposed
`docs/phase-6-stage-6.0.md`.

### Steps

1. Record actual revision, dirty files, migration head, service/task inventory and
   existing local verification. The current head migration is c510001; recheck before
   adding migrations. The recorded 1,111-test Phase 5 run is historical, not a new run.
2. Record Phase 5 sign-off or explicit owner authorization to implement while named
   earlier gates remain open. Hosted CI deferral does not waive failed performance.
3. Audit adapters, entry dataclasses, validation, persistence, story selection,
   projection, fixtures, pruning, CLI output, cache serialization and queues for image
   dependencies. Check existing data counts read-only; do not delete data in this stage.
4. Finalize ADR 0011 defaults: first two letters (not word initials), Unicode/case
   behavior, `NN` fallback, deterministic category choice and slug-based palette.
   Confirm story fields support selection without an extra HTTP call per card.
5. Document public `image: null` compatibility, category rename behavior and existing
   metadata invalidation requirements. Do not invent an icon endpoint or v1 field removal.
6. Decide the migration rollback/data recovery procedure and deployment ordering.
   Identify any externally provisioned media resources separately; absent source code
   is not proof that no operator has ever created a bucket.

**Tests and done when:** Baseline checks and dependency inventory are recorded;
contract fixtures and migration sequence are specified; open gates have explicit
statuses. No application implementation or acceptance is claimed by the ADR alone.

## Stage 6.1 — Stop image collection and preserve the public contract

**Goal:** Newly ingested articles no longer create unused image metadata.

**Primary files:** `backend/app/ingestion/`, `core/entries.py`, `services/articles.py`,
public schemas, relevant fixtures/tests, OpenAPI and generated frontend types.

### Steps

1. Stop `_register_image` calls and image association for new article saves. Remove
   unused candidate extraction/transport in adapters and normalizer after auditing
   their callers. Keep each of the seven ingestion stage boundaries intact.
2. Cover new saves, URL merges, GUID/content duplicates, failed saves and concurrent
   feed races. Preserve article links, text sanitization and feed SSRF defenses.
3. Retain legacy columns temporarily so old rows remain readable while consumers
   are migrated. Do not clear all historical rows as a side effect of ingestion.
4. Keep `image` present and null in every article-shaped public response, including
   search, story lead and coverage. Update the obsolete “until Phase 6” descriptions.
5. Regenerate OpenAPI/types; preserve envelopes, pagination, quotas and cache policies.
   No publisher image URL may leak through another field or error.

**Tests and done when:** Fixture feeds containing image URLs produce articles and
zero new Image rows; recorded outbound calls include feed retrieval only. Rollback
and deduplication cases pass, existing rows serialize safely and regenerated public
contracts match actual HTTP responses.

## Stage 6.2 — Remove image preferences and dormant runtime wiring

**Goal:** Story behavior and worker configuration no longer depend on publisher images.

**Primary files:** `services/stories.py`, `services/public_queries.py`, `config.py`,
Compose worker configuration, clustering/public-story tests.

### Steps

1. Remove image-presence tie-breakers from every automatic lead-selection path;
   document the remaining summary/publication/ID ordering from the existing rules.
   Preserve valid locked manual leads and all public-member eligibility checks.
2. Keep ingestion and public read choices consistent. Do not change clustering
   thresholds or rewrite quality labels to make a regression pass.
3. Decide whether stored automatic leads need reconciliation. If required, use
   bounded service-owned maintenance under the existing assignment lock, with
   captured scopes and `invalidate_after_commit`; GET requests must not repair rows.
4. Remove unused media/image queue routes and subscriptions only after confirming
   no deployed task depends on them. Do not discard broker messages or flush Redis.
5. Preserve public-arrival counts: a lead/icon presentation change is not a newly
   published article. Keep frontend refresh delivery disabled until Phase 7.

**Tests and done when:** Lead choices are independent of legacy image_id, manual
locks remain valid, clustering quality and assignment races pass, and metadata-only
changes invalidate affected representations after commit without increasing new_count.

## Stage 6.3 — Implement category selection and letter derivation

**Goal:** Give the web client a deterministic, reusable icon contract.

**Primary files:** Proposed `frontend/src/lib/category-icon.ts`, focused tests and
shared contract fixtures; ADR 0011 consumer notes.

### Steps

1. Consume existing generated category/article/story types. Do not hand-write API
   response types or issue an extra category fetch per article.
2. Implement first-public-category selection for articles, explicit category selection
   for category views, and primary-category/lead/fallback selection for stories.
3. Implement the ADR's Unicode-aware two-letter rule, preserving combining marks
   and handling uppercase expansion. Verify runtime support before choosing a
   grapheme API; avoid adding a dependency unless necessary and pinned.
4. Map a stable slug to a small fixed accessible palette; use neutral colors for
   unknown/missing categories. Renaming a category updates letters but not its slug color.
5. Publish language-independent input/output fixtures for future mobile consumers.
   Different categories may share letters; never use letters as an identifier.

**Tests and done when:** Politics→PO, Business→BU, mixed case, spaces/punctuation,
accents/composed forms, case expansion, short/missing names and multiple categories
behave as documented. Selection is stable across page filters and server/client rendering.

## Stage 6.4 — Build the accessible category icon component

**Goal:** Render letters consistently without fetching or generating image assets.

**Primary files:** Proposed `frontend/src/components/category-icon.tsx`, component
tests and existing styling conventions.

### Steps

1. Render text in a fixed-size CSS shape using the helper. Keep Server Component
   compatibility; add no client state or JavaScript requirement for basic rendering.
2. Reserve dimensions to prevent layout shift; support compact and standard sizes,
   long localized category labels, dark/light surfaces and text zoom.
3. Meet AA text contrast. Use the full category name for accessible labeling when
   needed; mark icons decorative when adjacent text already conveys the category.
4. Provide tested examples in a component harness. Avoid turning the health shell
   into an unrequested news page; actual headline/page integration remains Phase 7.
5. Render category values as text. No `next/image`, remote URL, canvas, inline HTML,
   generated SVG or raster asset is necessary.

**Tests and done when:** Component assertions and visual review cover palette,
fallback, accessible name/decorative mode, sizing and zoom. Rendering issues no
image/network request and works without client-side interactivity.

## Stage 6.5 — Retire legacy schema and retention queries

**Goal:** Remove obsolete image storage safely after runtime dependencies are gone.

**Primary files:** Models/imports, new Alembic migration, `services/retention.py`,
fixtures, CLI/report consumers and deployment notes.

### Steps

1. Verify no active writer/reader references Image or Article.image_id. Deploy
   compatible application code before the drop; old workers must not continue running
   against the new schema. Verify the actual head and create a new migration after it.
2. Back up and rehearse against a disposable populated PostgreSQL copy. Remove FK,
   column, indexes/table in dependency order; remove ORM imports and obsolete fixtures.
   Preserve articles, category/tag links, story assignments and all search objects.
3. Provide a working downgrade recreating the prior schema. State explicitly that
   downgrade cannot reconstruct deleted image metadata; restoring it requires backup.
4. Remove orphan-image queries from retention and update report/CLI expectations.
   If a stable external report shape exists, preserve an obsolete zero-valued field
   or document its deprecation before removal. Dry run must remain SELECT-only.
5. Do not issue S3 deletions or add storage SDKs. If real external media is discovered,
   record a separate inventory and approved cleanup procedure rather than guessing keys.

**Tests and done when:** Populated upgrade/downgrade/upgrade works on real PostgreSQL;
article/editorial data survives, retention remains bounded and dry run makes no writes,
and runtime code no longer queries retired schema. Recovery limits are documented.

## Stage 6.6 — Enforce acceptance and contract consistency

**Goal:** Verify the replacement end to end and retain earlier correctness gates.

**Primary files:** Backend/frontend tests, existing required-integration registry and
runners, workflow definitions, proposed `docs/phase-6-verification.md` and evidence.

### Steps

1. Add mandatory Phase 6 cases to the existing parameter-aware integration gate;
   retain Phase 3/4/5 registries, races and quality fixtures. Required runs must reject
   missing services/cases and skipped/xfail acceptance tests.
2. Exercise fixture ingestion through persistence to article/search/story HTTP:
   headline availability, zero image fetch/registration, image:null, correct categories,
   cache invalidation and unchanged polling semantics. Use isolated PostgreSQL/Redis.
3. Validate actual HTTP against regenerated OpenAPI, including bodyless HEAD/304;
   check fresh/repeated factory exports and frontend type drift.
4. Run backend lint/format/mypy/import checks, unit/integration tests, audits and
   Git-history secret scan; frontend lint/typecheck/format/test/build/audit. Run heavy
   work sequentially on this memory-constrained machine; preserve development volumes.
5. Record visual/a11y review, fixture results, actual commands and failures. No image
   throughput target or MinIO test suite is needed. Rerun affected public benchmarks
   if changed lead SQL/projections justify it; failed Phase 4/5 targets remain open.
6. Keep local results separate from hosted execution. Update workflow definitions
   where needed, but do not claim Actions ran or configure a remote in this stage.

**Done when:** Required local correctness, contract, migration and frontend checks
pass with evidence; performance regressions and unavailable checks have explicit
statuses. Formal phase acceptance still includes the recorded hosted/owner gates.

## Stage 6.7 — Hand off and record acceptance

**Goal:** Leave usable consumer and operator guidance for Phase 7.

**Primary files:** Proposed `docs/phase-6-handoff.md`, verification/evidence, README,
architecture, AGENTS, this plan and ADR 0011.

### Steps

1. Document category selection, letters, fallback, colors and accessible rendering
   with examples for web/mobile. Confirm v1 image remains null; no media URL is needed.
2. Record migration ordering, old-worker compatibility, backup/rollback limits and
   retirement of queue/retention behavior. Link actual checks and evidence commits.
3. Distinguish implementation, local correctness, visual acceptance, performance,
   hosted CI and owner sign-off. Preserve prior unresolved obligations and failures.
4. Carry explicit future GitHub actions: create/configure repository and remote,
   push the feature branch, open PR, enable Actions, obtain the first green run, then
   configure required checks/branch protection. Add real links only when available.
5. Obtain owner phase sign-off under the recorded gate dispositions. Keep D18 drafts
   inactive and revalidation delivery disabled until its separate Phase 7 prerequisites.

**Done when:** Documentation matches the implementation and every acceptance gate
has evidence or a named pending status. A handoff file alone is not phase sign-off.

## Acceptance matrix

| Requirement | Evidence | Stage |
|---|---|---|
| No image collection/fetching | Fixture feed → article tests, recorded requests and row counts | 6.1, 6.6 |
| Existing v1 clients remain compatible | image:null across article, search, story/coverage; runtime OpenAPI validation | 6.1, 6.6 |
| Leads ignore images; manual choices survive | Automatic tie, locked-lead, visibility and quality regressions | 6.2 |
| Icons reflect the category deterministically | Unicode, multiple-category, fallback and shared fixtures | 6.3 |
| Accessible icons require no assets | Component, contrast, zoom and visual review | 6.4 |
| Schema retirement preserves news data | Populated migration round trips and recovery instructions | 6.5 |
| Retention remains safe | Bounded prune, shared stories, SELECT-only dry run | 6.5 |
| Cache/polling and prior ingestion remain correct | Mandatory Phase 3–6 acceptance and races | 6.6 |
| Hosted execution and owner closure | Future Actions result and explicit owner decision | 6.7; pending |

## Stages that can be implemented together

These are review/commit batches, not a request for parallel agents or concurrent
resource-heavy test runs. Local commits can become PRs when GitHub is configured.

| Batch | Stages | Why they fit | Required check |
|---|---|---|---|
| A | **6.0** | Settle contract and retirement inventory first | Known dependencies and prior-gate disposition |
| B | **6.1 + 6.2** | Remove the image write path and behavioral dependencies together | Ingestion, lead, quality and contract regressions |
| C | **6.3 + 6.4** | Pure helper and visual component form a complete UI primitive | Shared fixtures, component tests and accessibility |
| D | **6.5** | Schema removal deserves a separate review/release boundary | Compatible runtime first; backup and migration round trip |
| E | **6.6 + 6.7** | Acceptance evidence and final handoff share one checkpoint | No failed/deferred gate relabeled as passed |

Batch C can be implemented before or after B once 6.0 is settled. Batch D requires B.
Keep the schema drop separate from the first change that stops writing images so
deployment order is reviewable. Do not combine this phase with building Phase 7 news
pages or setting up production AWS infrastructure.

## Developer verification workflow

Use existing commands in AGENTS.md: `./infra/scripts/test-backend.ps1` on Windows,
or `bash ./infra/scripts/test-backend.sh` on Linux/macOS, for isolated required tests.
Never combine standalone test/benchmark Compose with development Compose. Rebuild
the backend dev image only when necessary; no media dependencies are expected.

After schema-description changes, run `python export_openapi.py` from `backend/`
or the existing `openapi-export` Compose service, then `pnpm --dir frontend types`.
Install frontend dependencies with the frozen lockfile before checks. Use the
existing frontend lint/typecheck/test/build commands and repository audit equivalents.
Proposed test/report files above are deliverables, not commands available today.

Fresh implementation checks and remaining environmental limits are recorded in
the Phase 6 verification report. Historical Phase 4/5 evidence is preserved.
