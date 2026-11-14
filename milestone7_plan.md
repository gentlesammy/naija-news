# Milestone 7 — Public frontend MVP

> **Status (2026-11-14):** Stage 7.0 baseline and integration decisions are delivered locally; see [report](docs/phase-7-stage-7.0.md) and [ADR 0012](docs/adr/0012-public-frontend-integration.md). Stages 7.1-7.2 foundations and 7.3-7.4 public pages are implemented locally; see [foundation verification](docs/phase-7-stages-7.1-7.2.md) and [page verification](docs/phase-7-stages-7.3-7.4.md). Stages 7.5-7.11, browser review and phase acceptance remain pending; production HTTP checks retain a known failing no-JavaScript dynamic 404 view in Next.js.
> **Guidance:** [architecture.md](architecture.md) §§10a, 11, 13 and 15; [AGENTS.md](AGENTS.md); [README.md](README.md); structure follows [milestone6_plan.md](milestone6_plan.md).
> **Dependencies:** [Phase 4 handoff](docs/phase-4-handoff.md), [Phase 5 handoff](docs/phase-5-handoff.md), [Phase 6 handoff](docs/phase-6-handoff.md). Existing failed performance, visual-review and owner sign-off gates remain open.
> **GitHub/CI:** No Git remote or hosted execution is configured. Workflow files and local runners already exist. Local work can proceed; configuring a remote, pushing, enabling hosted checks and accepting the phase are separate owner actions.

## What this phase delivers

A responsive public news website: home, category, tag, story, publisher and search pages; server-rendered headlines; progressive pagination and search; an accessible new-headlines banner; and authenticated internal cache refresh. Headlines link to the publisher, show publisher and time, and reuse Phase 6 category letters. No publisher images, image storage, MinIO or media CDN work returns in this phase.

Flask remains the sole business API. Next.js consumes generated OpenAPI types through the shared API client; it never accesses PostgreSQL or Redis directly. Admin, accounts, production AWS deployment and mobile implementation remain later work.

## Existing foundation and gaps

| Foundation | Current state | Phase 7 work |
|---|---|---|
| Public Flask API | Articles, stories/coverage, discovery, updates, search and publisher autocomplete exist | Consume actual contracts; do not invent unsupported filters or endpoints |
| Frontend | Next.js health shell, strict TypeScript, Vitest, server-only health client | Extend shared client and add public routes/components |
| Category icons | Unicode helper, component, fixtures and documented fallback exist | Reuse directly; finish outstanding visual review on actual pages |
| Refresh sender | Exact-byte HMAC, scoped tags, commit-only publication, debounce/recovery exist | Compatible receiver, tagged fetches and safe activation |
| Frontend caching | Public page caching not implemented | Explicit per-resource freshness and invalidation mapping |
| Browser acceptance | Playwright/axe workflow is planned | Pin tooling and add isolated seeded stack runner |
| Infrastructure | Development Compose exists; production nginx planned | Minimal local proxy proof of internal-route denial; production deployment stays Phase 9 |

## Stage overview and dependencies

| Stage | Deliverable | Depends on |
|---|---|---|
| 7.0 | Baseline, route/contract/cache decisions and acceptance map | Existing handoffs and owner scope |
| 7.1 | Generated-type API client and error/freshness handling | 7.0 |
| 7.2 | Accessible layout, headline/story components and time formatting | 7.0; Phase 6 icons |
| 7.3 | Home, category and tag pages | 7.1–7.2 |
| 7.4 | Story coverage and publisher pages | 7.1–7.2 |
| 7.5 | Search page and publisher autocomplete | 7.1–7.2 |
| 7.6 | Cursor pagination and interactive search | 7.3–7.5 |
| 7.7 | Tagged fetches and authenticated refresh receiver | 7.0–7.1; final page dependencies from 7.3–7.5 |
| 7.8 | Hidden-tab-aware new-headlines polling | 7.3, 7.6; API updates contract |
| 7.9 | Internal-route isolation and end-to-end refresh activation proof | 7.7–7.8 |
| 7.10 | Complete local correctness, accessibility and performance acceptance | 7.3–7.9 |
| 7.11 | Consumer/operator handoff and acceptance ledger | 7.10 evidence, including failures |

Tests accompany each stage. The final acceptance stage combines evidence; it is not the first testing stage.

## Stage 7.0 — Baseline and integration decisions

**Goal:** Establish implementable contracts before building pages.

**Primary files:** Existing handoffs, frontend source/configuration, Compose, proposed `docs/phase-7-stage-7.0.md` and a new numbered ADR for significant cache/security decisions.

**Steps:**

1. Record revision, working-tree state, actual runtime/package versions, migration state and local verification. Confirm c650001 rollout separately; do not silently migrate existing data.
2. Inventory generated response/query types and supported filters. Define routes: `/`, `/categories/[slug]`, `/tags/[slug]`, `/stories/[id]`, `/publishers/[slug]`, `/search`. Resolve discovery slugs through bounded API pagination; distinguish missing resources from dependency failure.
3. Define URL-backed filters, ordering, page sizes, metadata/canonical URLs, empty/error/404 behavior and supported no-JavaScript journeys. Search must have a normal GET form.
4. Map every page fetch to backend invalidation scopes, including article lists, story lists/detail, discovery, publisher and search. Confirm tag spelling with the sender; no independent naming scheme.
5. Resolve server-only versus browser-safe client modules while keeping API transport under `src/lib/api/client.ts`. Internal origins/secrets must never enter browser bundles.
6. Record caching semantics for the installed Next.js version at implementation time. Explicitly settle server-IP quota aggregation: server requests share the API socket-IP budget. Do not bypass limits or trust arbitrary forwarded headers; any policy change needs reviewed architecture/security decisions.
7. Define isolated fixture stack and memory budget, performance measurement method, refresh timing timestamps and acceptance IDs. Record previous phase blockers without relabeling them passed.

**Done when:** Route/API/cache matrix, safe exposure topology, dependency gaps and acceptance cases are documented. This stage authorizes no production deployment or refresh activation.

## Stage 7.1 — Public API client

**Primary files:** `frontend/src/lib/api/`, generated schema, client tests and environment examples.

Extend the health-only client with typed public operations. Use generated schemas/operations, bounded timeouts, safe URL/query construction, cancellation and structured problem responses. Separate internal server origin from public browser origin. Never forward arbitrary URLs or secrets. Preserve response metadata, original freshness deadlines and conditional-response bodies: a 304 reuses the matching stored representation and is never parsed as JSON. If the client does not retain a representation, do not send its validator.

Treat 400 invalid cursor/version, 404, 422, 429/Retry-After, 503 and transport failure distinctly. Avoid automatic unbounded retries. Polling and errors remain no-store. Search cache identity includes all normalized query/filter/order parameters; hits must not extend backend snapshot or freshness deadlines.

**Done when:** Mocked transport tests cover each operation, envelope/problem parsing, URL encoding, timeout, 304 and retry boundaries. Browser builds contain no internal origin or secret. Regenerate artifacts only if an actual API contract changes.

## Stage 7.2 — Public shell and reusable components

**Primary files:** App layout/styles, navigation, headline/story lists, category icon integration and formatting helpers.

Build mobile-first semantic navigation, skip link, visible focus, loading/empty/error states and stable card dimensions. Reuse Phase 6 letters and NN fallback, including story lead-category selection. Display publisher, relative time and an accessible absolute date; UTC storage remains unchanged and absolute UI display uses WAT. Avoid hydration disagreement between server and browser clocks. Render text safely and publisher links with `target="_blank" rel="noopener noreferrer"`.

**Done when:** Component tests cover keyboard labels, Unicode/fallback, time boundaries and safe text/links. Narrow/wide viewport and zoom review is recorded. No image fetches occur.

## Stage 7.3 — Home, category and tag pages

**Primary files:** App routes, shared server list sections, metadata and route tests.

Render ranked top stories above chronological latest headlines, applying the same requested category/tag to both sections. Use bounded parallel reads where independent; prevent N+1 requests. Include real navigation and stable URL state. Define independent section failures without turning API outages into misleading empty results or 404s. Discovery absence is not proof of absence until required bounded traversal completes.

**Done when:** Fixture-backed pages show correct filtered stories/articles, metadata and error/empty states. Core content/navigation renders with JavaScript disabled. Story outlet counts use the API definition, not the loaded coverage-page length.

## Stage 7.4 — Story coverage and publisher pages

**Primary files:** Story/publisher routes and route tests.

Show story lead and outlet versions with story-bound coverage cursors; expose all coverage through bounded pages. Publisher pages use active publisher discovery and supported article filters. Preserve API eligibility decisions and category-icon selection. Missing/deactivated resources, exhausted coverage and dependency failures have distinct states.

**Done when:** Tests cover multiple coverage pages, incorrect story cursor, publisher filtering, missing/inactive data and outbound attribution. No per-card metadata requests are introduced.

## Stage 7.5 — Search and publisher autocomplete

**Primary files:** Search route/form, publisher selector, client operations and tests.

Render initial search results on the server from URL query/filter state. Match API validation and query language without implementing a competing search algorithm. Provide a labelled native GET form; add accessible autocomplete as an enhancement. Debounce requests, cancel obsolete work and reject late responses. Respect the shared 30/minute search/autocomplete quota and Retry-After. Preserve filters in navigation and reset cursors when inputs change.

**Done when:** Tests cover valid/invalid/empty query states, Unicode, literal publisher prefixes, quoted/exclusion queries, stale responses, keyboard selection and rate-limit recovery. Query terms render as escaped text.

## Stage 7.6 — Pagination and progressive interaction

**Primary files:** Small client components, shared list state, pagination tests.

Implement load more with opaque cursors and stable item identity. Disable duplicate in-flight requests; cancel/reset on filter changes. Preserve order and de-duplicate IDs without claiming newly arriving records belong to the old snapshot. An expired/invalid cursor offers a clear restart from the first page; never silently combine two ranked snapshots. Bound retained client pages and define recovery when limits are reached. Keep the server-rendered first page and ordinary navigation/search functional without JavaScript.

**Done when:** Tests cover repeated clicks, failure/retry, filter navigation, expiry, new arrivals, stable focus and screen-reader loading/status announcements.

## Stage 7.7 — Tagged caching and signed refresh receiver

**Primary files:** API fetch policies, `app/internal/revalidate/route.ts`, shared protocol fixtures and receiver tests.

Implement the exact existing Python signing protocol: HMAC-SHA256 over ASCII timestamp, a dot and raw body bytes. Verify actual sender header names, constant-time comparison and the 60-second timestamp window (including future timestamps). Bound body size and tags; require the sender's allowed scope grammar and 1–100 unique tags. Reject malformed signatures, encoding, JSON, methods and unauthorized scopes before invalidation. Keep secrets server-only; log no secrets/signatures. Define safe idempotent duplicate delivery behavior consistent with sender retries.

Tag all public cached dependencies from the 7.0 matrix. Select the installed framework's invalidation behavior that can satisfy the 15-second requirement; stale-while-revalidate semantics must not be mistaken for immediate freshness. Retain bounded TTL fallback and never cache polling/errors or carry expired cursor pages into new traversals. Keep backend delivery disabled until 7.9 passes.

**Done when:** Python-produced exact-byte fixtures verify in the receiver; tampered body, missing/wrong/expired/future signatures, oversized input and invalid tags cause no invalidation. Tests prove affected pages refresh and unrelated cached scopes retain their intended behavior.

## Stage 7.8 — New-headlines banner

**Primary files:** Polling client component, updates operation and fake-clock tests.

Start from the rendered article page's `meta.updates_version`, or an explicit `since=initial` baseline. Poll only supported scopes with no-store. Keep the displayed-feed baseline until the user refreshes; advancing it on every successful poll would lose unseen counts. Stop while hidden/unmounted, resume without request storms, and respect Retry-After/backoff. Invalid/expired versions require explicit baseline recovery. Do not promise scoped polling for filters the API does not support.

Announce “N new headlines” through a polite live region without moving focus. Clicking refresh resets pagination and replaces the feed/baseline consistently. Do not auto-insert rows while the reader is browsing.

**Done when:** Clock-controlled tests prove counts, hidden-tab suspension, cleanup, no overlapping polls, recovery and focus preservation. Under healthy conditions the visible tab can announce new content within 60 seconds.

## Stage 7.9 — Network boundary and live refresh proof

**Primary files:** Minimal nginx configuration, isolated Compose acceptance stack, receiver/sender integration tests and operator instructions.

Create a local same-origin public ingress that denies `/internal/*` with 403 while the worker can reach the receiver through the internal network. Prevent public bypass through an exposed frontend port in the tested exposure profile. Keep ordinary development topology explicitly separate. Do not provision AWS or silently enable delivery on the existing stack.

In a disposable fixture stack, configure matching secrets and enable delivery only after receiver authentication and public denial pass. Drive fixture ingestion through the normal commit/dispatcher path. Record commit, webhook receipt, next category-page response and visible-banner timestamps. Prove the new article is server-visible within 15 seconds and announced within 60 seconds; verify rollback sends nothing, burst debouncing, retry/recovery and secret/configuration failure. Fetch publisher data only through mocked fixtures.

**Done when:** Real cross-process HTTP evidence meets timing and isolation requirements. Document activation/disable steps for operators; actual environment activation remains separately recorded. Do not assume production networking is safe merely because the local proxy passed.

## Stage 7.10 — Local acceptance, accessibility and performance

**Primary files:** Playwright/axe configuration, seeded E2E runner, local commands, workflow definitions and proposed `docs/phase-7-verification.md`.

Pin browser/testing dependencies and provide Windows and Bash commands using an isolated stack with disposable PostgreSQL/Redis and no development volumes. Serialize expensive builds, browsers and backend suites on this memory-constrained machine; clean up only owned test resources. Retain earlier Phase 3–6 mandatory acceptance gates.

Run frontend lint, types, formatting, unit tests, production build and dependency audit; relevant backend/contract checks and full mandatory integration acceptance; then E2E against the production-mode frontend. Cover all routes, JavaScript-disabled core content, outbound links, pagination/search recovery, API failure states, internal denial, real refresh and polling. Run axe, keyboard/manual assistive-technology checks and responsive/zoom review.

Measure representative seeded pages with recorded mobile Lighthouse settings: Performance >=90, Accessibility >=95, CLS <0.1. Record hardware, dataset, cache state, repetitions and raw reports. API performance failures remain visible even when frontend scores pass. Store required case IDs and pass/fail/skip evidence; no skipped required case can count as acceptance. Add E2E to existing local/workflow tooling, recording hosted execution as pending.

**Done when:** All required local outcomes are recorded with revision and reproducible commands; failures have explicit disposition, not fabricated passes. Browser/tool availability failures remain pending manual/automated checks.

## Stage 7.11 — Handoff and phase acceptance

**Primary files:** Proposed `docs/phase-7-handoff.md`, verification ledger, README and architecture status updates.

Document routes, generated client boundaries, category icon behavior, cursor/polling recovery, caching/tag mapping, HMAC compatibility and proxy requirements. Include migration prerequisites, minimal environment placeholders, stack startup, acceptance commands, memory-safe cleanup, refresh activation/disable and rollback. Distinguish implemented, locally verified, environment-enabled, hosted-verified and owner-accepted states.

List remaining human actions explicitly: review visuals/accessibility; resolve inherited performance/security findings; configure the intended GitHub repository/remote; push a feature branch and open a PR when authorized; configure hosted settings and required checks; obtain the first green hosted run; approve phase acceptance. Never push directly to main or claim an existing workflow file is a successful CI run.

**Done when:** Another developer can run and diagnose the public site from the handoff. Formal sign-off remains pending until named outstanding gates are resolved.

## Recommended implementation batches

| Batch | Stages that can be implemented together | Reason / gate |
|---|---|---|
| A | 7.0 | Resolve API, cache and exposure contracts first |
| B | 7.1 + 7.2 | Shared transport and display foundations; independent after agreed contracts |
| C | 7.3 + 7.4 | Reuse list sections, resource resolution and card components |
| D | 7.5 + 7.6 | Search/filter changes and cursor state must agree; 7.5 can start alongside C after B |
| E | 7.7 + 7.8 | Cache refresh and banner logic can develop independently after their prerequisites; delivery stays disabled |
| F | 7.9 | Integrate and verify network/authentication before enabling test delivery |
| G | 7.10 + 7.11 | Collect final evidence and prepare handoff together; do not close acceptance before results exist |

Receiver protocol tests in 7.7 may start alongside page work after B; final tag coverage waits for C/D. Do not combine security activation with an unverified receiver, or postpone pagination/error tests until the final batch. Batching is an implementation grouping, not authorization to spawn agents or run resource-heavy suites concurrently.
