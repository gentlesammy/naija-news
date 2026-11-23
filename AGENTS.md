# AGENTS.md

Stages 4.10–4.11 add mandatory Phase 4 acceptance cases, live OpenAPI validation, an isolated 100k-article HTTP benchmark and the consumer handoff. See [current verification](docs/phase-4-verification.md), [handoff](docs/phase-4-handoff.md) and [ADR 0009](docs/adr/0009-public-api-acceptance-and-isolated-benchmarks.md). Apply new index migration **c410001** after existing **c430001**. Hosted CI is deferred by the owner; Phase 4 sign-off remains pending.

Conventions for anyone (human or AI agent) working in this repository. Read [architecture.md](architecture.md) first. If this file and the architecture disagree, stop and ask.

> Status (2026-11-12): Phases 0–2 are complete. Phase 3 implementation through Stages 3.0–3.10 is ready for review, including mandatory integration CI, quality artifacts, and real cross-process refresh proof. See [the current handoff](docs/phase-3-handoff.md) for local results and limits. Hosted acceptance and owner phase sign-off remain pending: this checkout has no Git remote. Stage 4.1 public schema/cursor foundations are implemented at the owner's request; Stages 4.0-4.11 are implemented locally, with final acceptance pending, including ranked coverage, accurate polling, response caching, and HTTP validators. Earlier Stage 4.2 verification passed 560 backend tests (194 integration); the current batch evidence is linked above. Hosted CI is deferred by the owner. See [Stage 4.0 evidence](docs/phase-4-stage-4.0.md). See [Stage 4.1 evidence](docs/phase-4-stage-4.1.md) and [ADR 0003](docs/adr/0003-public-contract-foundations.md). Strict mypy passes on 95 files and six import contracts are kept. D18 seed activation is deferred by the owner; delivery stays disabled until the Phase 7 receiver exists. Earlier live-publisher evidence is historical.

## Current milestone checkpoint

- **Stages 8a.12–8a.13 (2026-11-23):** [Acceptance ledger](docs/phase-8a-verification.md),
  [operator handoff](docs/phase-8a-handoff.md) and [ASVS review](docs/security/phase-8a-asvs.md).
  Required backend tests retain Phases 3–6 and add exact admin cases, including
  the Flask route and authority matrix. The serial admin browser runner requires
  both the production synthetic and isolated HTTPS lanes. Restricted challenge
  creation and cancellation record primary audit events in the owning
  transaction. Rollout still uses `c880001`. See the ledger for measured outcomes
  and pending independent, manual, deployment, hosted and owner gates.

- **Stage 8a.11:** [Report](docs/phase-8a-stage-8a.11.md) and
  [ADR 0025](docs/adr/0025-isolated-https-admin-acceptance.md) introduce the
  standalone admin HTTPS lab. Use `infra/scripts/verify-admin-stack.ps1` or
  `.sh` to bind a disposable loopback nginx listener, migrate with a separate
  runtime role, and test browser cookies and cross-process admin authority.
  The runner owns the TLS material, credentials, network, and cleanup.
  All five local case groups passed with the pinned Linux client, including
  six Chromium journeys. Thirteen lower-layer Flask tests passed. Windows
  host TLS resets and the verified Linux fallback are recorded in the report.
  Stage 8a.12 adds mandatory evidence and independent review.

- **Stages 8a.9–8a.10:** [Report](docs/phase-8a-stages-8a.9-8a.10.md) and
  [ADR 0024](docs/adr/0024-admin-interface-and-browser-authority.md) add the
  dynamic Next.js admin shell, account self-service, and owner users, invitations,
  and sessions. Keep all admin requests in the shared typed client and CSRF and
  proofs in memory. Recheck API permission, fresh step-up, and the selected
  target before submitting owner changes. The admin proxy supplies a new strict
  CSP nonce to Next and the response. Run the dedicated production Playwright
  config for synthetic browser journeys. Local verification passed 148 Flask
  integration tests, 360 frontend tests, the production build, and 13 Chromium
  scenarios. Checkout migration head is c880001. Stage 8a.11 is the isolated
  HTTPS integration checkpoint.

- **Stage 8a.8:** [Report](docs/phase-8a-stage-8a.8.md) and
  [ADR 0023](docs/adr/0023-admin-notification-delivery.md) add an opt-in sender,
  post-commit Celery wakeup and recovery sweep, separate encrypted private invite
  delivery, and offline country-change detection during successful login activation.
  Apply **c880001 after c860001** before deploying the updated admin code. Preserve
  the before/after active-owner recipient union and the lease/attempt budget. Never
  put invitation proofs in owner alerts, logs or Celery arguments. Production
  admin credentials require a checksum-pinned DB-IP Country Lite MMDB and SES
  uses only the EC2 role. Development rollout, SES activation and owner acceptance
  remain pending. All 1,353 tests pass locally (726 integration). Stage 8a.9 adds
  the admin shell and enrolment UI.

- **Stages 8a.6–8a.7 (2026-11-22):** [Report](docs/phase-8a-stages-8a.6-8a.7.md)
  and [ADR 0022](docs/adr/0022-admin-authentication-and-account-lifecycle.md) add CLI
  bootstrap/emergency recovery, password/TOTP login, step-up and guarded account,
  session and invitation management. Apply **c860001 after c810001** before updated
  readers/writers; it stores encrypted pending challenge factors. Development is
  untouched. All sensitive writers retain management lock 801001 and current
  session/permission checks. Enrolment/recovery never issues a full session;
  challenge consumption and TOTP replay state commit with pending reservation
  before Redis install/SQL activation. Routine reset/demotion/deactivation must
  preserve a usable enrolled owner; sole-owner emergency replacement confirms the
  new factor before atomic change. Reissue cancels old unused invites and pending
  setup; proofs for the same account conservatively cancel other outstanding
  challenges. Tokens/codes/setup secrets are once-only private outputs, not logs.
  Generate separate admin artifacts; public contracts stay unchanged. Actual
  notification dispatch/country detection remains 8a.8, UI 8a.9–10, real HTTPS
  acceptance 8a.11 and final review/handoff 8a.12–13. Read the report for actual
  checks and retained failures; hosted/security/owner gates remain open.
  Mandatory local backend verification passes 1,324 tests (712 integration),
  including 72 account lifecycle cases. Strict mypy covers 122 application files,
  and all six import contracts pass.

- **Stages 8a.4–8a.5 (2026-11-17):** [Report](docs/phase-8a-stages-8a.4-8a.5.md)
  and [ADR 0021](docs/adr/0021-bounded-admin-sessions-and-request-guards.md) add bounded
  Redis/SQL session authority, audited revocation/rotation, explicit permissions,
  pre-auth/session CSRF, quotas and durable lockout. Sensitive writers must recheck
  permission and session under management lock 801001 before account locks/mutation.
  Use factory-injected independent APISpec state through the single API extension;
  never import business layers into extensions and thereby into core. Generate
  admin artifacts with python export_admin_openapi.py and pnpm types:admin; public
  artifacts remain separate. Only CSRF bootstrap ships by default; login/owner flows
  remain 8a.6–7. Exact HTTPS ADMIN_ORIGIN is required for admin requests, empty fails
  closed. Runtime docs default off; enabling requires owner+fresh step-up. Migration
  head stays c810001 and development is untouched. See the report for actual local
  results, retained failures and inherited/security/hosted/owner gates.
  Final verification (2026-11-18): 1,245 mandatory backend tests, 104 final focused tests,
  351 frontend tests and build pass; strict mypy covers 118 app files and all six
  import contracts remain kept. Unregistered admin paths retain 404/405 without
  origin/dependency access; explicit MethodView HEAD permissions match GET and
  custom OPTIONS handlers are rejected. Hosted/independent/owner gates remain open.

- **Stages 8a.1–8a.3 (2026-11-17):** [Report](docs/phase-8a-stages-8a.1-8a.3.md)
  adds identity/audit/intent storage in c810001 after c650001, bounded Argon2id,
  account-bound AES-GCM, durable TOTP/recovery consumption and transactional audit
  with leased intent recovery. Credential helpers support owning and nested caller
  transactions. Runtime audit privileges require the explicit reviewed role script;
  use a non-superuser, non-owning runtime role, not migration credentials. Default
  credential configuration stays disabled; no admin routes/session login or actual
  sender exists yet. Development is not migrated. The mandatory local run passes
  1,143 tests; final focused 22-case acceptance covers provisioning hardening.
  Image pip audit findings, hosted, security-review and owner gates remain open;
  see the report for exact results and rollout limits.

- **Stage 8a.0 (2026-11-16):** [Baseline](docs/phase-8a-stage-8a.0.md),
  [ADR 0020](docs/adr/0020-admin-security-contracts.md) and
  [threat model](docs/security/phase-8a-threat-model.md) settle admin identity states,
  scoped auth/self-service permissions, CSRF bootstrap, durable revocation/audit,
  keys, quotas and local HTTPS acceptance. Documentation only; admin runtime starts
  in 8a.1. Development remains c410001 with a superuser role; checkout head is
  c650001. Restricted runtime-role tests and populated rollout are separate gates.
  Prior failures, hosted CI and owner acceptance remain open.

- **Stages 7.10–7.11 (2026-11-16):** [Verification](docs/phase-7-verification.md),
  [handoff](docs/phase-7-handoff.md) and [ADR 0019](docs/adr/0019-public-frontend-acceptance-and-handoff.md)
  deliver pinned Playwright/axe/mobile Lighthouse acceptance on the disposable
  protected ingress, exact required-case evidence validation, sequential local/CI
  commands and operator recovery. 1,121 backend / 347 frontend tests and seven axe
  scans pass; browser results are 34 pass / five inherited no-JS 404 failures.
  All twelve mobile Performance samples fail (68–80); Accessibility 96 / CLS 0 pass.
  The ledger records actual outcomes and remaining
  manual/404/performance/security/hosted/owner gates; implementation is separate
  from formal acceptance. Earlier evidence stays historical. Development delivery
  remains disabled and its database is unchanged. No remote/push/deployment occurs.

- **Stage 7.9 (2026-11-16):** [Verification](docs/phase-7-stage-7.9.md) and [ADR 0018](docs/adr/0018-isolated-ingress-and-live-refresh-proof.md) deliver standalone docker-compose.refresh.yml, nginx-only loopback ingress and a real pipeline/Celery/HTTP/browser proof. API/frontend/data/worker/beat have no published ports; ingress alone joins the edge network. Generated credentials, tmpfs data, fixture target guards and all-profile cleanup protect development resources. Public denial/authentication pass before isolated delivery starts. The final 11-case run passes: 64 public 403 checks, server freshness upper bound 11.217s, visible banner 34.091s, rollback suppression, bounded per-tag burst delivery, secret retry and lost-enqueue recovery. Playwright 1.64.1 uses a fresh owned browser profile. Current frontend 347 tests pass. Failed trials and cleanup corrections are retained. Next is 7.10 full acceptance; development delivery stays disabled and its database is not migrated. Hosted CI, owner sign-off and inherited findings remain open.

- **Stages 7.7–7.8 (2026-11-15):** [Verification](docs/phase-7-stages-7.7-7.8.md) and [ADR 0017](docs/adr/0017-guarded-news-cache-and-global-update-banner.md) record guarded tagged first-page news envelopes, the Python-compatible signed receiver and global-only new-headlines checks. Validate original response deadlines outside Next cache; immediate tag expiration uses {expire: 0}. Discovery/search/handoff/continuations/updates/errors stay uncached. Authenticate and validate the entire bounded batch before invalidation; duplicates may safely repeat expiration. Home/category/tag polling retains the displayed article baseline, pauses hidden work and honors shared backoff. Explicit recovery cannot replace old-row history; native Refresh replaces both sections/cursors/baseline. 347 tests/build and 10 production cache/receiver cases pass. The 53-case page smoke retains five inherited visible-404 failures; audit high gate passes with one moderate finding. Next is 7.9 protected ingress and normal commit timing. Delivery remains disabled; no API/schema/migration/dependency change or hosted/owner acceptance is claimed.

- **Stage 7.6 (2026-11-15):** [Verification](docs/phase-7-stage-7.6.md) and [ADR 0016](docs/adr/0016-bounded-progressive-pagination.md) record explicit Load more for article feeds, ranked stories, search and coverage, with unchanged native SSR/navigation. Frontend cursor and stories_cursor are independent on home/category/tag feeds and map only to their owning API cursor; publisher/coverage/search parsing stays strict. Typed scopes, generation guards and remount identity cancel/reset obsolete work. Keep API order/first-seen IDs; never refetch a first page to merge snapshots. Retain at most five API pages/100 articles/50 stories; reject over-cap appends whole and retain Next page recovery. Expiry/repeating tokens/uncertain identity offer explicit restart with displayed rows kept. 429/503 backoff is shared with query UI and sends no automatic retry; backend quotas remain authoritative. Stable button focus and polite status are tested. Vitest now uses one worker/fileParallelism false after observed startup timeouts under memory pressure; final 267 tests/21 files and build pass. HTTP retains five inherited 404 visibility failures; browser sandbox review remains pending. No API/schema/migration/handoff/refresh change. Next is 7.7; delivery remains disabled until receiver/network proof.

- **Stage 7.5 (2026-11-15):** [Verification](docs/phase-7-stage-7.5.md) and [ADR 0015](docs/adr/0015-public-search-and-publisher-autocomplete.md) record /search, the native q/category/publisher GET form, server-rendered ranked results and filter-preserving next/restart links. Text bounds use NFC/Python whitespace but preserve raw submitted q; PostgreSQL alone parses/folds/ranks. PublisherPicker keeps a native short-name field and adds a nameless combobox after hydration; only canonical slugs become filters. Typed autocomplete requests debounce 400 ms, start at least two seconds apart, abort obsolete work and reject late results. Browser-memory Retry-After deadlines block edited queries and require explicit retry; the real shared socket-IP quota stays authoritative. Search is no-store/noindex/no-referrer; no live article-query fetch, cache, storage, polling, migration or API contract change. 244 tests and build pass; 44 HTTP cases retain five inherited visible-404 failures, and browser startup remains blocked. Executed stage sections/evidence are preserved. Next is 7.6.

- **Stage 7.4c (2026-11-15):** [Verification/previews](docs/phase-7-stage-7.4c.md) and [ADR 0014](docs/adr/0014-news-wire-ui-and-reading-density.md) record the owner news-wire revision: flat compact rows, exact interface palette, local licensed Plus Jakarta Sans, horizontal API-driven categories and actual other-outlet identities without coverage reads per cluster. FeedDensity preserves server children/Cosy markup and enables accessible spacing-only controls after matching hydration; selection is per mounted feed with no storage/tracking/requests. The Phase 6 icon contract and 7.4b handoff logic remain unchanged. 194 frontend tests/build pass; HTTP retains five visible-404 failures and browser review is blocked by Windows sandbox startup. Prior evidence/executed stage sections are unchanged. Next is 7.5 search.

- **Stage 7.4b (2026-11-15):** [Verification](docs/phase-7-stage-7.4b.md) records the `/out/[id]` publisher handoff. All headline surfaces use lib/article-link.ts; API article.url remains the publisher URL. The server resolves only a safe ID through the typed no-store article read and checks response identity; every query parameter is rejected before API access. The two-visible-second client timer pauses while hidden, cancels on manual Continue/Stop/unmount, and stays stopped on Back/restoration. Automatic continuation uses location.replace; manual Continue stays in the handoff tab. Route headers enforce no-store/noindex/no-referrer. HandoffAdSlot is inactive/collapsed; no ad integration, tracking, environment switches or new quota exists. Frontend checks pass locally; browser transition review and five dynamic no-JavaScript 404 views (including missing handoff) remain acceptance gaps. Next is 7.5 search.

- **Stage 7.4a (2026-11-15):** [Verification/previews](docs/phase-7-stage-7.4a.md) record the modern public UI, original asset-free Brand/BrandMark, shared tokens and responsive coverage/latest layouts. 148 frontend tests and production build pass. Offline populated previews use typed fixture props and built CSS; fixtures never enter live page loaders. Search navigation is hidden until 7.5 exists. Browser visual/zoom review, inherited dynamic404 failures, audit and hosted/owner gates remain open. Stage 7.4b subsequently adds the handoff documented above.

- **Owner scope update (2026-11-15):** Stages 7.4a (modern UI, delivered above) and 7.4b (branded publisher handoff, delivered above) precede search 7.5; see [ADR 0013](docs/adr/0013-modern-ui-and-branded-publisher-handoff.md). The /out/[id] route resolves only public article IDs through the API; arbitrary destination parameters and publisher proxy-fetching are forbidden. Manual Continue stays available and future advertising remains inactive. Earlier acceptance gates are unchanged.

- **Stages 7.3-7.4:** [Verification](docs/phase-7-stages-7.3-7.4.md) covers the public home/category/tag/story/publisher pages, bounded category resolution, request-scoped metadata/read reuse and server-rendered cursor links. Missing resources use explicit public not_found or exhaustive category discovery; outages and cursor errors remain distinct. SITE_URL is the only canonical origin. Blocking metadata preserves actual 404 statuses; reads remain no-store. Production smoke exits nonzero for four dynamic 404 views absent from no-JavaScript HTML in Next.js; do not claim those acceptance cases passed. No API/schema/migration/quota change. Search, enhanced load-more, tagged refresh, browser acceptance, hosted CI and owner sign-off remain pending.

- **Stages 7.1-7.2:** [Verification](docs/phase-7-stages-7.1-7.2.md) records the typed public transport, OpenAPI-derived runtime response rules, server-only origin adapter and shared public shell/news components. All API access stays in lib/api/client.ts via fixed operations; server.ts supplies the private origin. Requests remain no-store with no conditional validators or retries. Run pnpm types for schema.d.ts and response-contract.json; local/hosted contract checks compare both. Category icons and common server time snapshots are reused. Later pages, tagged cache/receiver, browser visual acceptance, hosted CI and owner sign-off remain pending.

- **Stage 7.0 (2026-11-14):** [Baseline](docs/phase-7-stage-7.0.md) and [ADR 0012](docs/adr/0012-public-frontend-integration.md) settle public routes, client boundaries, guarded tagged caching, global-only polling and isolated refresh acceptance. Stages 7.1-7.2 foundations are delivered below; subsequent stages remain pending. Discovery/search/continuations are frontend no-store; content tags match the existing sender. Existing API socket-IP quotas stay unchanged. Development DB reports c410001; c510001/c650001 rollout is pending, with no migration or restart performed. Refresh stays disabled until receiver and external denial pass together. Prior performance/visual/hosted/owner gates remain open.

- **Phase 6 (2026-11-14):** Category letter icons and publisher-image retirement are implemented locally; see [verification](docs/phase-6-verification.md), [handoff](docs/phase-6-handoff.md), [ADR 0011](docs/adr/0011-category-icons-replace-publisher-images.md) and [plan](milestone6_plan.md). Migration c650001 follows c510001; stop old readers/writers and back up before dropping legacy image metadata. Downgrade restores schema, not deleted values. The v1 image field stays null; clients use generated category types and the shared Unicode fixtures. Automatic leads use summary/publication/ID, with manual locks preserved. `flask stories reconcile-leads` repairs at most 100 stories per owning transaction; invalidation is commit-only and arrivals are unchanged. Required integration gates retain Phases 3–5 and add Phase 6 ledgers. No media storage/tasks or MinIO service is introduced. Browser visual review, hosted CI and owner sign-off remain pending as recorded; earlier phase obligations remain open.

- **Stage 5.10:** The [consumer/operator handoff](docs/phase-5-handoff.md) documents current search/autocomplete contracts, c510001 rollout/recovery, bounded diagnostics and remaining GitHub/owner actions. Documentation is delivered locally; recorded correctness passed, search performance failed, hosted CI is deferred and owner sign-off is pending. Preserve historical evidence hashes and Phase 3/4 obligations. Ordinary ingestion maintains generated vectors without manual reindexing; normalization/dictionary changes require reviewed recomputation and index maintenance. No live migration or deployment is performed by this documentation stage.

- **Stage 5.9:** The standalone 100k benchmark now supports `--suite phase4|phase5|all` (PowerShell: `-Suite`). It verifies independent search membership and equivalent parsed cold variants, coordinates setup/timed batches/cleanup, records actual query-cache hits and snapshot captures, and retains raw samples/profiles/plans. Full search acceptance requires both concurrency levels, 300 samples, 20 warmups, selective GIN use and every p95 below 150 ms. Current measured targets fail; do not mark performance or phase sign-off complete. Ranked SQL reuses the shared eligibility SELECT directly to avoid a redundant Article self-join. No migration, dependency, quota or budget change is introduced. See [verification and evidence](docs/phase-5-verification.md).

- **Stage 5.8:** `tests/phase5_requirements.py` adds mandatory parameter-aware Phase 5 integration requirements to the existing gate while retaining Phase 3/4 registries. Required runs reject absent integration modules/cases, missing disposable service URLs, skips and xfails, and write both `phase4-acceptance.json` and `phase5-acceptance.json`. Search and publisher query runtime OpenAPI/HTTP protocol cases are required through the existing integration modules. See [Stage 5.8 verification](docs/phase-5-stage-5.8.md) for local checks and the hosted-CI deferral.

- **Stage 5.7:** Search and publisher query facades select explicit RANKED_POLICIES in services/public_cache.py, inside navigation-owned reads. The separate model-free core/query_cache.py atomically bounds encoded responses at 128 entries/1 MiB each/16 MiB total in one hash; accounting and payloads share eviction, first fills retain original timestamps and admission failure is no-store. Canonical query/filter/policy/database-generation/page identities and snapshot references precede reuse; final fresh generation/snapshot/scope checks precede HTTP selection. Search freshness also ends at its original five-second rank epoch. Existing HTTP hooks supply weak ETag/Age/deadlines and bodyless HEAD/304; limiter fail-closed behavior remains. Internal navigation loaders default to uncached reads for navigation-only callers/tests; public facades enable caching. No new version writer is introduced; actual writes retain invalidate_after_commit, and future manual/raw writers must register their existing scopes. See [verification/handoff](docs/phase-5-stage-5.7.md).

- **Stage 5.6:** Publisher `q` mode is implemented behind `services.publishers.list_public_publishers`; see [verification/handoff](docs/phase-5-stage-5.6.md). Optional list-schema presence selects strict text validation and joins the existing search 30/minute scope before parsing, including empty/repeated q. Prefix matches suppress fuzzy fallback; otherwise folded queries of at least three characters use the indexed normalized-name `%` predicate plus strict float4 similarity >0.30. Owning reads set the trigram threshold transaction-locally and share SearchBudget; original 60-second snapshots freeze `(mode, id)` positions with live activation/membership rechecks, query/policy/generation bindings and fresh drift retries. Unfiltered discovery/tokens/cache remain unchanged. Query mode bypasses the old response policy and is no-store until Stage 5.7; never pass q to the unfiltered public-cache policy.

- **Stage 5.5:** `GET /api/v1/search` is registered as a thin schema/service/schema route with current OpenAPI/frontend types; see [verification/consumer notes](docs/phase-5-stage-5.5.md). The existing app-owned Redis limiter enforces shared 120/minute news and separate 30/minute search scopes before validation, including HEAD, conditional and invalid reads. SEARCH_RATE_LIMIT_PER_MINUTE is a code security setting validated within 1–30; no new env var. Exact search CORS, OPTIONS exemptions, socket-peer identity and fail-closed 503/Retry-After 5 are preserved. Search is no-store with no validators until Stage 5.7. Stage 5.6 adds publisher query mode to that same dedicated scope.

- **Stage 5.4:** Ranked search navigation is implemented locally through `services.search.list_search`; see [verification/handoff](docs/phase-5-stage-5.4.md). Signed v2 snapshot ordinals bind query/filter/policy/database generation, retain original 60-second expiry and recheck live membership. Capture/reuse drift retries fresh owning transactions at most twice; streamed fetches/retries share SearchBudget and a separate timeout-control cursor. Existing item/byte/aggregate limits remain. Stage 5.5 exposes this facade; response caching remains Stage 5.7.

- **Stage 5.3:** SQL search matching/filtering/ranking is implemented locally at the owner's request. See [verification and handoff](docs/phase-5-stage-5.3.md). `services/search.py` owns clean REPEATABLE READ/READ ONLY transactions; active caller transactions fail without rollback. SEARCH_SQL_BUDGET_MS defaults to 2000 with a validated 1–2000 ceiling. Candidate/public batches cap at 101/100 and SQL ranks use the five-second epoch/six-hour decay. Stage 5.4 adds navigation above; HTTP/cache/limiter integration remains later work.

- **Stage 5.2:** Search schemas, NFC query normalization, versioned SQL-folded query identities and 400 query problems are implemented locally at the owner's request. See [verification/handoff](docs/phase-5-stage-5.2.md). `PublisherSearchQuerySchema` is separate from the current paging-only publisher route. Preserve structural → text → cursor-syntax precedence; SQL folding/byte-size and semantic checks belong to later services. Do not replace the v1 SQL fold with Python accent stripping. Search routes, dedicated limits and hosted acceptance remain pending.

- **Stage 5.1:** Search storage is implemented locally at the owner's explicit request. Migration **c510001 after c410001** adds `public.search_fold_v1`, a stored weighted Article search vector/GIN index, and the publisher name trigram expression index. Apply before updated ORM writers; populated upgrades need a backup/maintenance window. Read [verification and operations](docs/phase-5-stage-5.1.md). Preserve the v1 dictionary rules; normalization changes need stored-vector recomputation and index rebuilds. Search routes remain later stages; Phase 4 acceptance and hosted CI remain pending.

- **Stage 5.0:** Baseline and search contracts are delivered locally; see [the report](docs/phase-5-stage-5.0.md), [ADR 0010](docs/adr/0010-search-contracts.md) and [plan](milestone5_plan.md). Follow the ADR for normalization, ranked snapshots, query errors, dedicated quotas and bounded search cache admission. The Stage 5.0 report preserves its original authorization boundary; the subsequent Stage 5.1 request authorizes storage implementation above.

- **Stages 4.10–4.11:** Mandatory acceptance retains Phase 3 and requires the Phase 4 requirement registry, including parameter variants. Actual HTTP responses validate against committed OpenAPI; HEAD/304 are bodyless protocol checks. Snapshot identity drift restarts the owning read transaction; caller-owned navigation transactions return 503 without rollback. Migration c410001 adds reverse category/tag indexes. Benchmark only with standalone `docker-compose.benchmark.yml` via `infra/scripts/benchmark-backend.ps1` or `.sh`; it refuses existing data and never uses development volumes. See the verification and handoff above for measured results and pending hosted/sign-off gates.

- **Stage 4.9:** All public news requests share 120/minute per socket IP in Redis, including invalid/cached/conditional reads. Probes, docs, and OPTIONS are exempt. Limiter errors return 503/Retry-After 5; no worker-local fallback. Exact public CORS excludes admin and unknown namespaces. See [ADR 0008](docs/adr/0008-public-rate-limits-and-cors.md) and [verification](docs/phase-4-stage-4.9.md).

- **Stages 4.7-4.8:** Domain facades select explicit cache policies in services/public_cache.py; schemas allowlist JSON and the model-free core response cache verifies identities around hits/fills. Clean owning read sessions use fresh transactions per materialization; active caller transactions bypass caching without rollback. The HTTP hook applies weak validators and original Age/deadlines, with shorter story epochs. Cursor/snapshot/database-generation checks precede page reuse. Health, updates, problems, and uncertain reads are no-store. See [ADR 0007](docs/adr/0007-public-response-cache-and-http-freshness.md).

- **Stages 4.5-4.6:** Story filters must match the same eligible member; ranking includes all public members. SQL captures frozen order/scores at a five-second UTC epoch in the bounded 60-second Redis snapshot store; current eligibility/leads/counts are re-read. Coverage uses story-bound chronological cursors. Updates decode separately signed 24-hour versions and observe state/count in one PostgreSQL statement; every polling response is no-store. Response caching/ETags are implemented in Stages 4.7-4.8; limits remain Stage 4.9. See [ADR 0006](docs/adr/0006-story-ranking-and-update-polling.md).

- **Stages 4.3-4.4:** Seven public routes, cursor v2, atomic first-public arrivals, and bounded reference snapshots are implemented. Migration c430001 must precede updated workers/API. Direct API imports of models/ingestion/tasks remain forbidden; service-to-model traversal is allowed. Metadata versions publish only after commit; future approval/activation writers must flush and register arrivals while holding the existing assignment lock. See [ADR 0005](docs/adr/0005-phase-4-public-endpoints.md).

- **Historical Stage 4.1 foundations:** Public schemas and signed cursor primitives are implemented with 107 new tests. The full byte-verified source/fixture copy passes 539 tests (173 integration, no skips). At that checkpoint, public news routes were not registered. Query parsing rejects unknown/repeated keys; Stages 4.2-4.4 now supply visibility, bounded projections, and snapshot validation. Stage 4.0 local verification is complete; see [ADR 0003](docs/adr/0003-public-contract-foundations.md) and [current evidence](docs/phase-4-stage-4.1.md).

- **Stages 3.9–3.10 local verification:** 432 backend tests pass (173 integration, no skips), mypy passes on 64 files, and six import contracts are kept. Required CI gates reject missing services/cases and skipped/expected-failure integration tests. A two-process worker test verifies 30 commits → one broker message → one signed refresh. Cold and repeated factory exports now match the committed contract. The handoff records quality metrics and operational limits. First green hosted CI and owner sign-off remain pending; see [the current report](docs/phase-3-handoff.md).
- **Historical Stage 3.8 checkpoint (2026-11-08):** 423 backend tests passed (172 integration, no skips); see [Stage 3.8 evidence](docs/phase-3-stage-3.8.md).
- **Phase 0 — Foundations (complete):** Milestone 1 (core stack) and Milestone 2 (tooling, frontend shell, CI pipeline, pre-commit hooks) are complete.
- **Phase 1 — Data model and seed data (complete):** Core SQLAlchemy models, Alembic migration with round-trip test, launch seed YAMLs, and idempotent `flask seed` CLI command are implemented and tested.
- **Phase 2 — Ingestion stages 1–4 and 6 (complete):**
  - **Milestone 2.1:** SSRF guard (`safe_fetch`, IP validator), text sanitization with `nh3`, and dependency pinning.
  - **Milestone 2.2:** Source adapters (`rss`, `news_sitemap`), conditional GET (ETag / Last-Modified), Stage 1 fetch & Stage 2 parse.
  - **Milestone 2.3:** Stage 3 validation (domain allowlist, 7-day staleness, review flags), Stage 4 deduplication (guid, url_hash with category merge, content_hash), Stage 6 atomic save (`begin_nested()`), and 7-stage pipeline orchestrator with exponential backoff.
  - **Milestone 2.4:** Distributed Redis mutex locking (`DistributedLock`, `redis_lock`), Celery worker/beat scheduling (`schedule_due_feeds`, `fetch_feed`).
  - **Milestone 2.5:** 180-day article retention pruning, orphan cluster/image cleanup, 30-day log pruning, zero-mutation dry run, and CLI operations (`flask feeds fetch <id>`, `flask retention run --dry-run`).
  - **Milestone 2.6:** Live publisher smoke test against live web (10 out of 10 launch publishers verified: Punch, Vanguard, Premium Times, Channels TV, Daily Trust, BusinessDay, Nairametrics, ThisDay, Tribune Online, Leadership; 169+ articles ingested; Cloudflare 403 on TheCable/Guardian and 404 on Pulse documented and replaced).
- [milestone2_plan.md](milestone2_plan.md) tracks the completed Phase 0 tooling milestone. [milestone3_plan.md](milestone3_plan.md) tracks Phase 3, with Stage 3.0 evidence and decisions recorded separately from later implementation.
- **Stage 3.1 (verified):** `core/entries.py` holds primitive classification/validation values; `core/text.py` supplies shared matching normalization. New models are `ReviewItem` and `UnmappedLabelObservation`, with alias metadata and mapping constraints in migration `c31a001`. Apply the migration before running updated models on an existing database. Seed review drafts under `backend/seeds/review/` are never loaded by the default seed command; existing editorial values are preserved.
- **Stages 3.2–3.3 (verified):** Category/tag service functions and `ingestion.classifier.classify_entry` return proposals without commits or implicit autoflush. Pass existing manual assignments explicitly when classifying existing articles. The app-owned tag dictionary reads only committed rules and the Redis protocol key `v:tag_dictionary`; Stage 3.6 publishes committed changes. Stage 3.8 activates the classifier in the full pipeline.
- **Stage 3.4 (verified):** `services.clustering.propose_cluster` and `propose_for_entry` stream eligible PostgreSQL candidates and return read-only join/suggest/new proposals. Current join/suggestion thresholds are 0.30/0.25, selected on development pairs; the 300-pair component fixture passes its gates. Stage 3.5 must acquire its transaction-scoped advisory lock before proposal reads and own atomic persistence. The proposer does not reserve membership. See the evidence for first-pass labels, feed-default corrections, and exposed holdout limitations.
- **Stage 3.5 (verified):** `services.articles.save_article(..., classification=...)` owns atomic classified persistence and the outer commit/rollback. `services.stories` takes the fixed transaction advisory lock before proposals, requires READ COMMITTED, recomputes publicly eligible aggregates, and preserves valid locked manual leads. Review helpers upsert open items without committing. Call the save service with a clean owning session; nested helpers only flush. All membership/public-eligibility writers must use the same advisory-lock ordering. Explicit legacy callers without classification retain singleton assignment; the pipeline always supplies classification.
- **Stages 3.6–3.7 (verified):** `core.cache.invalidate_after_commit` registers scalar scopes per session transaction; successful savepoints merge, rollback discards, and only outer commit publishes without SQL. Future cache keys/ETags must use `read_versions(...).identity`, including server identity/generation/scope epochs. `services.tags` tracks ORM Tag/TagAlias changes for `v:tag_dictionary`; raw SQL/Core table writers must register intent explicitly. The injected refresh dispatcher uses Redis revision snapshots, leases, ten-second per-tag debounce, bounded retries, and an enabled-only recovery sweep. Signing lives in `core.revalidate`; actual fixed-origin HTTP stays in `core.security`. Delivery defaults to disabled until the Phase 7 receiver and external `/internal/*` denial exist. See the linked evidence for protocol and operational bounds.

## Project at a glance

Stage 3.8's pipeline orchestrates all seven stages and owns no database commits.
`services.publishers` owns run/feed/rejection writes; partial entry failures are
counted separately, cause backoff, and retain old validators for retry. URL duplicate
lookups are read-only; additive merges and named uniqueness recovery occur under
the save lock and preserve manual links. Stage 7's registrar runs before the save
commit; publication remains after commit. `services.retention` owns pruning and
repairs all affected stories (including SET NULL duplicate references); its dry run
is SELECT-only. Auto-disable uses the same lock/aggregate/refresh protocol.

- `backend/`: **Flask** REST API (final decision, see `docs/adr/0001-flask-backend.md`; do not introduce FastAPI or other ASGI frameworks). Flask-Smorest + Marshmallow for the API and OpenAPI, Flask-SQLAlchemy + Flask-Migrate on PostgreSQL 16, Celery + Redis for background jobs.
- `frontend/`: Next.js App Router, TypeScript strict, Tailwind. It is a pure API client.
- `infra/`: Postgres init exists; nginx, Terraform for AWS (EC2, S3, CloudFront), deploy and backup scripts are planned. `docs/`: ADR 0001 and the generated public OpenAPI spec exist; the admin spec is planned.
- Target production architecture: one AWS EC2 instance with Docker Compose. Category letter icons replace publisher-image delivery under ADR 0011; deployment and backup infrastructure remain planned.
- A future React Native app will consume the same API. Never build frontend-only shortcuts into the backend.

## Architecture rules (local import checks and CI workflow configured)

Backend layout (architecture.md §5): `app/models/`, `app/schemas/`, `app/services/`, `app/api/v1/`, `app/ingestion/`, `app/tasks/`, `app/core/`, plus `app/extensions.py`, `app/config.py`, and `app/errors.py`. A domain gets the same file name in each layer (`models/articles.py`, `services/articles.py`, …).

1. Routes (`app/api/v1/*`) are Flask-Smorest Blueprints and stay thin: `@blp.arguments(Schema)` → call one service function → `@blp.response(Schema)`. No queries, no commits, no business logic.
2. `api/` imports `services/`, `schemas/`, `errors`, `extensions`. Never `models/`, `ingestion/`, or `tasks/`.
3. `services/` holds business logic and Flask-SQLAlchemy queries, and owns transactions (`db.session.commit()`). There is no repository layer.
4. `models/` holds tables and relationships only. Every model is imported in `models/__init__.py` so Flask-Migrate sees it.
5. `tasks/` holds thin Celery wrappers only (`@shared_task`). Logic lives in `ingestion/` or `services/` as plain functions. Tasks run inside a Flask app context automatically.
6. The ingestion pipeline has **seven fixed stages** (architecture.md §7): fetch approved source → parse → normalise and validate → check existing → categorise and tag → save and update story cluster → invalidate cache and refresh. Every stage is a separate, separately tested function. Do not merge stages or skip one for a "fast path".
7. New source types are new adapters in `ingestion/sources/` implementing `SourceAdapter`. Stages 3–7 must not branch on `source_type`.
8. Cache invalidation only happens through `core/cache.invalidate_after_commit(...)`. Never bump versions or call revalidation before the transaction commits.
9. `core/` must not import from `models/`, `services/`, `ingestion/`, `tasks/`, or `api/`.
10. A significant design change needs an ADR in `docs/adr/NNNN-title.md`.

## Coding conventions

### Python
- Python 3.12, full type hints, strict mypy on `app/` configured in `backend/pyproject.toml`. Run `python -m mypy app`; documented third-party overrides apply. Current verification is recorded in architecture.md §15.
- Formatting and linting: `ruff format` + `ruff check`. Line length 100.
- Flask-SQLAlchemy with SQLAlchemy 2.x style: `db.Model` with `Mapped[]` columns, `db.session.execute(db.select(...))`. No legacy `Model.query`.
- Validation and serialisation go through Marshmallow schemas in `app/schemas/`. Never hand-parse `request.json` in a route.
- Names: modules `snake_case`, classes `PascalCase`, constants `UPPER_SNAKE`.
- Raise `AppError` subclasses from `app/errors.py` (`NotFound`, `ValidationFailed`, `Conflict`, …). They become problem+json. Never return error tuples from services. Use `flask_smorest.abort` only for HTTP-only concerns in routes.
- No `print`. Use `logging.getLogger(__name__)`. Logs are JSON with a request ID (`app/logging_config.py`).
- Config comes only from `app/config.py` (env vars, `.env` loaded by python-dotenv in development). Read settings with `current_app.config[...]`. Never read `os.environ` elsewhere.
- Extensions are created once in `app/extensions.py` and initialised in `create_app()`. Never create a second `SQLAlchemy()`, `Api()`, or `Celery()` instance.

### TypeScript / Next.js
- `strict: true`. No `any` without an inline justification comment.
- Server Components by default. Add `"use client"` only for interactivity.
- All API access goes through `src/lib/api/client.ts`, which uses types generated from OpenAPI. Never hand-write API types.
- Never use `dangerouslySetInnerHTML`. Article text is plain text.
- Outbound article links: `target="_blank" rel="noopener noreferrer"`. Stage 7.4b opens the ID-based branded handoff in that new tab; its validated publisher Continue link then uses the same tab with noreferrer/noopener retained. See ADR 0013; never accept arbitrary destination query URLs.
- Accessibility: semantic HTML, visible focus, labelled controls, AA contrast.

### Database and migrations
- Every schema change ships as an Alembic migration with a working `downgrade`.
- Review autogenerated migrations by hand. Never edit a migration that has already been merged.
- Timestamps are `timestamptz` in UTC. Convert to WAT only in the UI.
- Tests run against real PostgreSQL. Do not add SQLite shims.

### API
- Breaking changes require `/api/v2`. Within v1 only additive changes are allowed.
- Responses, including health probes: `{ "data": ..., "meta": {...} }`. Health success metadata is `{}`. Readiness failures use HTTP 503 `application/problem+json` with numeric `status`, `code="service_unavailable"`, and per-dependency `checks` (architecture.md §10).
- List endpoints use cursor pagination, with a maximum `limit` of 100.
- After changing any schema or route, regenerate and commit the available contract artifacts. Currently run `python export_openapi.py` from `backend/` on the host to regenerate `docs/openapi/v1.json`. `make openapi` now regenerates the public spec through the tools-profile `openapi-export` service. `make types` runs `openapi-typescript` against the public spec and refreshes the checked-in frontend types. The admin API remains planned.

## Security rules (non-negotiable)

- All outbound HTTP from ingestion goes through `app/core/security.py`, which provides the SSRF guard. Never call `httpx` directly elsewhere. ADR 0002's separate `post_internal_revalidation` helper in that same module targets only the configured internal origin plus `/internal/revalidate`; it accepts no caller-supplied URL, follows no redirects, and does not weaken the publisher `safe_fetch` guard.
- Feed content is stored as plain text (sanitised with nh3). URLs must be http(s).
- Never commit secrets. Add new env vars to `.env.example` with a placeholder value.
- No raw SQL string building. Use bound parameters only.
- New dependencies: pin versions in the lockfile, prefer well-maintained packages, and note the reason in the PR.
- Tests must never make real network calls. Use `respx` and the fixtures in `backend/tests/fixtures/feeds/`.
- Every admin route lives under the `admin` blueprint (session + CSRF checks) and **must** declare `@requires("<permission>")`. The app refuses to start otherwise. When adding a route, add it to the route × role matrix test. Never register admin routes elsewhere.
- Owner-level actions (removal execution, blocklist, publisher disable, admin management) also require `@requires_step_up`.
- Never weaken a security default (TOTP, lockout, session lifetimes, CSRF, step-up, audit database grants) without an ADR and explicit approval.
- Destructive or bulk admin operations run as `admin_jobs`: bounded, idempotent, with progress reporting. Never loop over thousands of rows inside a request.
- Keyword rules and mappings are plain strings. Never evaluate admin-supplied regex, templates, or code.
- Admin free-text fields (reasons, notes) are plain text. Never render them as HTML.
- Operational settings belong in database tables editable from the dashboard, not in code or env, unless they are security- or quality-gated (e.g. clustering thresholds).
- Every admin mutation calls `audit.record(...)` inside the same transaction.
- Publishers and feeds are soft-deleted (`is_active = false`) from the dashboard. Hard delete is CLI-only.
- Storage: Phase 6 no longer introduces application S3 operations. If future separately approved work needs them, `app/services/storage.py` remains the single provider abstraction; no other module may call `boto3` or the S3 API directly. Backup infrastructure remains a separate deployment concern.
- Icons: render the first two category-name letters using the ADR 0011 selection, Unicode and accessibility rules. Never fetch, serve or return publisher-origin image URLs. Do not introduce image processing or uploaded SVG support. The former media pipeline is superseded.
- There is no endpoint that fetches an arbitrary URL on request, except the admin-only, rate-limited `feeds/test` dry run.
- Only `approved` sources are ever scheduled. Article links must match the publisher's `allowed_domains`. Rejected entries go to `rejected_items`, never silently dropped.
- The revalidation webhook must stay HMAC-signed and internal-only (`/internal/*` is denied at nginx).
- Clustering thresholds may only change if the labelled precision/recall test still passes.
- AWS: no static access keys anywhere. Use the instance IAM role. All infrastructure changes go through Terraform in `infra/aws/`.

## Commands

The Makefile now exists. Backend and stack targets wrap Docker Compose; frontend targets call host `pnpm`. On Windows without GNU Make, run the equivalent commands below. Run `pnpm install --frozen-lockfile` before frontend targets.

For real-service tests on Windows, prefer `./infra/scripts/test-backend.ps1` from the repository root (requires the built backend dev image). It uses `docker-compose.test.yml` as a standalone file, creates uniquely named disposable PostgreSQL/Redis services, applies migrations, runs pytest, and cleans up. Never combine that file with the development Compose file. Existing integration fixtures truncate tables; manual test URLs must target disposable test services. See the Stage 3.0 baseline report for isolation details.

The full Windows/Bash runners default to `--require-integration`; explicit targeted
arguments can omit it. The strict option requires both test URLs, core Phase 3/4 acceptance
modules and parameter variants, development/holdout quality cases, both assignment races, and the real
cross-process test; skips/xfails fail the gate. `--phase3-evidence-dir` writes JSON
evidence. CI also uploads JUnit using `-o junit_family=xunit1`. See the handoff.

### Available now (completed foundation and started tooling)
```bash
# Stack (from repo root)
cp .env.example .env                                   # first time; replace every "change-me"
docker compose up --build                              # postgres, redis, migrate, api, worker, beat, frontend
docker compose down                                    # stop (add -v to also wipe DB/Redis volumes)
docker compose logs -f api worker beat
docker compose run --rm api flask --app wsgi db upgrade
docker compose run --rm api pytest                     # full suite, inside the container
docker compose run --rm -e TEST_DATABASE_URL -e TEST_REDIS_URL api pytest -m integration

# Backend on the host (from backend/)
python -m venv .venv
.venv/Scripts/activate                                 # Windows; on macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
pip install --no-deps -e .                          # install the backend package for both pytest entry points
pytest                                                 # unit + API tests; no DB or Redis needed
pytest --cov=app --cov-report=term-missing
ruff check .
ruff format --check .
python -m mypy app
lint-imports
pip-audit
bandit -r app -q
python export_openapi.py                              # host: writes ../docs/openapi/v1.json
flask --app wsgi run --debug                           # http://localhost:5000/docs
flask --app wsgi routes
flask --app wsgi db migrate -m "describe change"       # new migration (review it by hand)
celery -A celery_app worker --loglevel=INFO            # add --pool=solo on Windows
celery -A celery_app beat --loglevel=INFO
```

### Makefile targets and limitations

| Target | Current behavior / equivalent without Make |
|---|---|
| `make up`, `make down`, `make logs` | `docker compose up --build -d`, `docker compose down`, `docker compose logs -f api worker beat` |
| `make migrate` | `docker compose run --rm api flask --app wsgi db upgrade` |
| `make test-backend` | `docker compose run --rm api pytest -m "not integration"`; unit/API suite |
| `make test-integration` | `bash ./infra/scripts/test-backend.sh --require-integration -m integration`; standalone disposable PostgreSQL/Redis; Windows: `./infra/scripts/test-backend.ps1` |
| `make lint-backend` | `docker compose run --rm api sh -c "ruff check . && ruff format --check . && python -m mypy app && lint-imports"` |
| `make audit-backend` | `docker compose run --rm api sh -c "pip-audit && bandit -r app -q"`; local Docker checks pass |
| `make openapi` | `docker compose build api` then `docker compose run --rm --no-deps openapi-export`; the exporter alone mounts `/docs` writable |
| `make types` | `pnpm --dir frontend types` |
| `make test-frontend` | `pnpm --dir frontend test` |
| `make e2e` | `bash ./infra/scripts/accept-public-frontend.sh`; Windows: `./infra/scripts/accept-public-frontend.ps1`; isolated production browser/axe/Lighthouse plus real refresh proof, nonzero on required failure |
| `make test-refresh` | `bash ./infra/scripts/verify-refresh-stack.sh`; Windows: `./infra/scripts/verify-refresh-stack.ps1`; standalone disposable ingress/commit/browser proof |
| `make ci` | Aggregates backend lint/unit/integration tests/audits and frontend lint/typecheck/format/tests/build/audit. Contract drift and Git-history scanning also run in GitHub Actions. |

Rebuild the backend dev image after dependency changes. `uv.lock` is not present; the current install path uses pinned requirements files. The CI workflow is present; its first hosted run is pending.

### Future workflows (not yet available)

```bash
# Locally (from backend/, with uv and a running postgres):
uv sync
uv run pytest                                    # all tests
uv run pytest tests/unit                         # fast, no DB
uv run pytest tests/integration -k dedup         # targeted
uv run pytest tests/unit/ingestion               # the seven pipeline stages, isolated
uv run pytest tests/integration/test_clustering_quality.py   # precision/recall gate
uv run pytest tests/api/admin -k "matrix or audit"             # route × role authz + audit coverage
uv run pytest --cov=app --cov-report=term-missing
uv run flask db migrate -m "describe change"     # new migration
uv run flask feeds fetch <feed_id>               # run one feed synchronously
uv run flask admin create <email> --role owner   # bootstrap the first owner (others are invited from the dashboard)
uv run flask admin reset-2fa <email>             # recovery for a lost TOTP device
uv run flask retention run --dry-run             # preview the 180-day prune
```

Phase 6 uses category letter icons and does not add MinIO or media storage services. Test icon rendering locally; publisher network calls remain mocked and tests must never use real AWS.

### Infrastructure (planned)
```bash
cd infra/aws && terraform fmt -check && terraform validate && terraform plan   # CI runs fmt + validate
infra/scripts/deploy.sh                          # run on the instance via SSM; pulls images, migrates, restarts
```
Never run `terraform apply` against production without explicit approval.

### Frontend (scaffold available)
```bash
make test-frontend                   # pnpm --dir frontend test
make e2e                             # pnpm --dir frontend exec playwright test (stack must be up)

# Locally (from frontend/):
pnpm install --frozen-lockfile
pnpm dev
pnpm lint && pnpm typecheck && pnpm test
```

### Contract
```bash
make openapi                         # builds shared backend image, then regenerates docs/openapi/v1.json
make types                           # regenerate frontend/src/lib/api/schema.d.ts
```

### Local CI aggregate
```bash
make ci                              # backend lint/tests/audits + frontend lint/typecheck/format/tests/build/audit
```

## Definition of done

- Tests added or updated for the change. For a bug fix, the test fails before the fix.
- The `make ci` checks and GitHub Actions workflow must pass. On Windows without GNU Make, run the listed equivalent commands; record checks that cannot run locally. The full Git-history Gitleaks scan requires a Git checkout.
- Migration added if the schema changed. OpenAPI and types regenerated if the API changed.
- No new lint suppressions without a comment explaining why.
- Docs (architecture.md, ADRs, this file) updated if conventions or boundaries changed.

## Git

- Branch from `main`: `feat/…`, `fix/…`, `chore/…`, `docs/…`.
- Conventional Commits (`feat(ingestion): add conditional GET`).
- Never push directly to `main`. Every change goes through a PR with green CI.

## Design System & UI Rules (Nigerian News Aggregator)

**Owner revision (2026-11-15):** This is the target visual direction for subsequent
public UI work, including the publisher handoff and future search pages. It
supersedes the earlier card/featured-panel styling and system/serif typography
recorded for 7.4a and in ADR 0013; that ADR's handoff behavior remains in force.
[architecture.md section 11](architecture.md#11-frontend) records the same direction.
This owner revision defines visual requirements; implementation evidence is separate
from acceptance status. Preserve executed/cleared milestone plans, checkpoints, verification reports
and evidence as historical records; do not rewrite or reopen them to apply this
revision. Record subsequent visual work and its verification separately.
[Stage 7.4c](docs/phase-7-stage-7.4c.md) implements this revision locally before
7.5 search; browser visual/zoom acceptance remains pending.

### Aesthetic direction

- Use a utility-first, high-density editorial news wire inspired by NewsNow.co.uk
  and Bloomberg Terminal light mode, with original NaijaNews branding.
- No generic SaaS cards, drop shadows, glassmorphism, hero banners or stock thumbnail
  grids. Use compact story rows and crisp 1px horizontal rules (`border-neutral-200`).
- Apply the same visual language to home/category/tag/publisher/story views, the
  branded publisher handoff and their empty/loading/error states. Preserve readable
  mobile layouts, visible focus, keyboard access, AA contrast and 200% zoom usability.

### Colour palette

- Canvas: `#FAF9F6` (warm newsprint) and `#FFFFFF` (feed surface).
- Primary ink: `#111827` (unread headlines); `#6B7280` (visited headlines and metadata).
- Brand accent: `#006B3F` (active filters and section rules; live indicators only
  when backed by real functionality).
- Breaking alert: `#B91C1C`, as a subtle inline text badge only when supported by
  actual editorial data; no full-width loud banner or inferred breaking status.
- These tokens govern interface styling. Keep the Phase 6 deterministic category
  icon colours, two-letter rules, reserved dimensions and NN fallback unchanged;
  changing that shared web/mobile contract requires separately reviewed work.
- Use CSS `:visited` for visited-link styling without inspecting or storing browsing
  history. Recheck contrast for every actual foreground/background/state pairing.

### Typography

- Primary UI/headlines: IBM Plex Sans or Plus Jakarta Sans; headline line-height 1.35.
  Bundle the selected font locally with a system sans-serif fallback; do not add
  third-party font requests or copy another site's assets.
- Timestamps/counters: locally bundled JetBrains Mono or `font-variant-numeric:
  tabular-nums`. Preserve the existing semantic time values and WAT presentation.

### Key UI components

1. **Top topic bar:** A horizontally scrollable, keyboard-accessible strip.
   Suggested labels include Top Stories, Politics, Economy & Naira, Super Eagles,
   NPFL, Tech & Startups, Entertainment and States. Resolve working destinations
   from actual public API categories/tags; these examples do not authorize invented
   slugs, hardcoded unavailable routes or implicit taxonomy/seed changes. Top Stories
   may target the existing ranked-feed section. Additional topics require real
   editorial configuration before links are shown.
2. **Density switcher:** Working Compact | Cosy | Comfortable controls with an
   accessible selected state and stable focus. Change row spacing only; preserve
   API ranking, counts, cursor bindings and content. Supply a readable server-rendered
   default without JavaScript; no inert toggle may ship.
3. **Story cluster row:** Show the lead headline, actual publisher/count/time data,
   indented sub-sources and inline topic tags. Story-list `other_outlets` supplies
   publisher identities, not their article headlines. Use existing story coverage
   for individual reports, preserving eligibility and pagination. Do not invent
   headlines or fetch every cluster's coverage during the initial feed render;
   retain the ordinary Compare link without JavaScript.

### Functional boundaries to preserve

- Keep Flask/API-first access, server-rendered core content, safe text and the Phase 6
  no-publisher-image policy. No API, taxonomy, storage or migration change is implied.
- Preserve 7.4b's ID-resolved handoff, two visible seconds, immediate same-tab Continue,
  Stop, hidden/stale/Back safeguards and no-store/noindex/no-referrer protections.
  Headline links retain the new-tab safety attributes; API article.url stays intact.
- Advertising remains inactive/collapsed. Density controls and visual changes must
  not add tracking, change quotas or enable refresh/campaign delivery.
