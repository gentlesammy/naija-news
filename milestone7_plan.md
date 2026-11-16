# Milestone 7 — Public frontend MVP

> **Status (2026-11-16):** Stages 7.0–7.9 are implemented locally; their linked stage reports preserve historical evidence. Stages 7.10–7.11 acceptance tooling and handoff are implemented locally; see [current verification](docs/phase-7-verification.md) and [handoff](docs/phase-7-handoff.md). Actual automated outcomes, required failures, pending manual review and inherited/hosted/owner gates remain separate from implementation. Phase acceptance is pending.
> **UI checkpoint:** Stages **7.4a–7.4c** are implemented locally; their stage reports retain the design/handoff evidence. Current browser and performance results belong to Stages 7.10–7.11 above. Manual visual/zoom/assistive approval remains pending; [ADR 0013](docs/adr/0013-modern-ui-and-branded-publisher-handoff.md) still governs the handoff behavior.
> **Design revision:** 7.4c implements the owner-approved news-wire rules in AGENTS.md and architecture.md section 11; see [verification](docs/phase-7-stage-7.4c.md). Implementation is local; browser visual acceptance remains pending. Completed stage descriptions and evidence remain historical records.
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
| Frontend | Typed API client, modern public pages and branded handoff implemented locally | 7.4c news-wire visual revision before search; preserve existing behavior/tests |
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
| 7.4a | Modern NaijaNews branding and public UI polish | 7.1-7.4 |
| 7.4b | Branded article handoff and inactive future ad-slot boundary | 7.4a; existing article detail client |
| 7.4c | News-wire UI revision, topic bar, density controls and compact cluster rows | 7.4a-7.4b; owner design revision |
| 7.5 | Search page and publisher autocomplete | 7.4c; 7.1-7.2 |
| 7.6 | Cursor pagination and interactive search | 7.3–7.5 |
| 7.7 | Tagged fetches and authenticated refresh receiver | 7.0–7.1; final page dependencies from 7.3–7.5 |
| 7.8 | Hidden-tab-aware new-headlines polling | 7.3, 7.6; API updates contract |
| 7.9 | Internal-route isolation and end-to-end refresh activation proof | 7.7–7.8 |
| 7.10 | Complete local correctness, accessibility and performance acceptance | 7.4a-7.4c; 7.3-7.9 |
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

## Stage 7.4a - Modernize the public UI before search

**Goal:** Deliver the visual polish missing from the functional page foundation.

**Primary files:** App layout/styles, shared shell/navigation, headline/story/page
components, original NaijaNews brand mark/wordmark and populated visual fixtures.
Follow [ADR 0013](docs/adr/0013-modern-ui-and-branded-publisher-handoff.md).

**Steps:**

1. Define original branding and reusable colour, typography, spacing, border, focus
   and elevation tokens. Start with a professional deep-green/neutral news-site
   direction. Do not copy NewsNow assets or use publisher photographs.
2. Improve header/category navigation, lead-story prominence, compact headline
   rows, publisher/time labels and coverage counts. Provide coherent desktop and
   readable mobile layouts with working controls.
3. Apply the design to home/category/tag/publisher/story pages, including empty,
   unavailable, validation and not-found states. Preserve category letters, safe
   content, cursor URLs, attribution and server rendering.
4. Review populated fixtures, long/Unicode titles and empty/outage states at
   360/768/1440px and 200% zoom. Preserve AA contrast, focus, keyboard navigation,
   stable dimensions and no-image behavior. Do not judge design only on the empty
   development database or seed that database implicitly for screenshots.
5. Deliver the logo/wordmark and component styling that 7.4b reuses; search adopts
   it in 7.5. Do not add inert search controls before search works.

**Done when:** Existing routes share the modern visual system; populated previews
and accessibility checks are recorded; frontend lint/types/tests/build pass.
Browser/sandbox and inherited dynamic404 failures remain named acceptance gaps
until verified. Visual implementation precedes search rather than waiting for 7.10.

## Stage 7.4b - Add the branded publisher handoff

**Goal:** Show NaijaNews branding before each publisher article, with an extension
point for future advertising.

**Primary files:** Proposed `/out/[id]` page, typed article-detail read, shared
article-link helper, small countdown component, response headers and tests.

**Steps:**

1. Resolve a safe article ID with the existing no-store public API operation. Never
   accept an arbitrary destination query URL. Keep v1 article.url as the actual
   publisher URL for other clients. Do not create a publisher-fetch proxy.
2. Render the original NaijaNews logo/wordmark, headline, publisher and destination
   hostname. Propose a two-second visible branding transition, then use
   location.replace to navigate to the validated publisher in the already-opened tab.
3. Offer Continue now immediately and a control to stop automatic navigation.
   Start/pause timing with page visibility, clean up on unmount, avoid focus changes
   and countdown announcement spam. Without JavaScript use the normal Continue
   link; restored/Back pages must not create redirect or advertising loops.
4. Use one helper for latest, top-story leads, story lead/coverage and later search
   headlines. Outer links retain target=_blank and noopener/noreferrer; Continue
   navigates within that tab. Publisher website links remain ordinary direct links.
5. Apply no-store/noindex/no-referrer and omit the route from sitemaps. Hidden,
   missing, unsafe-ID and failed article reads never auto-redirect. Handle
   Retry-After and extra API quota use without bypasses or arbitrary URL fetching.
6. Add an inactive optional ad-slot boundary. No ad provider, tracking, paid delivery
   or forced advertisement ships here. Future operator settings belong in the
   database/dashboard with Phase 8b permission/audit controls. A proposed five-second
   visible-delay quality cap and immediate Continue prevent an unbounded wait.

**Done when:** Fake-clock tests prove continue/cancel/hidden/unmount/Back behavior;
all headline surfaces share safe ID resolution; malicious redirect parameters fail.
Production fixture checks prove no-store/noindex/no-referrer and visible branding/
manual continuation without scripts. Browser checks verify the visible transition
and final destination using local fixture publishers. The existing dynamic404
no-JS failure remains a required failing gate until fixed, including missing
handoff views. Advertising stays inactive and branding uses the 7.4a visual system.

## Stage 7.4c - Apply the news-wire UI revision

**Status:** Implemented locally; [verification](docs/phase-7-stage-7.4c.md) and [ADR 0014](docs/adr/0014-news-wire-ui-and-reading-density.md) record component/HTTP evidence and pending browser/404 acceptance. Next is 7.5 search. This is new work, not
an amendment to executed/cleared stages 7.4a or 7.4b. Their plans, checkpoints,
verification reports and evidence stay unchanged.

**Goal:** Apply the owner's high-density editorial direction from
[AGENTS.md](AGENTS.md#design-system--ui-rules-nigerian-news-aggregator) and
[architecture.md section 11](architecture.md#11-frontend) across the existing public
site, preserving its API contracts and branded publisher journey.

**Primary files:** Shared public shell/navigation, headline/story/page/state and
handoff components, global tokens/styles, a small density client component,
locally bundled font/license assets, populated previews and regression tests.
Record new results separately in proposed `docs/phase-7-stage-7.4c.md` and
`docs/evidence/phase7/stage7.4c/`; retain earlier evidence as historical snapshots.

**Steps:**

1. Replace the public card/grid/hero presentation with compact editorial rows,
   crisp 1px horizontal separators and tight vertical rhythm. Remove drop shadows,
   glassmorphism and decorative featured panels. Retain original NN/NaijaNews
   branding and API story order. Apply the design to home/category/tag/publisher/
   story pages, publisher handoff and all empty/loading/error/not-found components.
2. Apply newsprint `#FAF9F6` / white `#FFFFFF` surfaces, unread ink `#111827`, visited
   headlines/metadata `#6B7280` and editorial green `#006B3F`. Use CSS :visited
   without collecting browsing history. Reserve inline red `#B91C1C` for genuine
   editorial breaking data; do not add a breaking/live badge when no supporting
   data/function exists. Preserve the Phase 6 category-letter colour contract,
   reserved icon dimensions, safe text, NN fallback and no-publisher-image policy.
3. Bundle IBM Plex Sans or Plus Jakarta Sans locally, with its redistribution
   licence and a system sans-serif fallback. Use headline line-height 1.35;
   timestamps/counters use tabular-nums or locally bundled JetBrains Mono. Avoid
   external font requests and layout shifts; retain semantic times and WAT display.
4. Build a horizontally scrollable, keyboard-accessible topic bar using actual
   public API categories/tags. Suggested labels are editorial targets, not new
   taxonomy or invented slugs. Top Stories may link to the ranked-feed section;
   other topics need real destinations before display. Do not seed/change the
   database or add per-link API requests to manufacture the suggested topic list.
5. Add working Compact | Cosy | Comfortable spacing controls. Use a readable Cosy
   server-rendered default; expose an accessible selected state and preserve focus.
   Density affects spacing only, never data order, content, counts, cursor bindings
   or eligibility. Without JavaScript the default feed remains usable and inactive
   controls must not masquerade as functional. If preferences are persisted, handle
   unavailable storage and hydration safely without tracking.
6. Render story clusters as lead rows with indented sub-source identities and inline
   topic tags. Use actual publisher/count/time fields. Story-list other_outlets
   supplies publisher identities only; individual report headlines belong to the
   existing paginated coverage read. Keep ordinary Compare navigation functional
   without JavaScript and avoid fetching coverage for every cluster on initial render.
7. Preserve 7.4b's ID-only handoff, new-tab safety attributes, two visible seconds,
   immediate same-tab Continue, Stop/focus, hidden/stale/Back safeguards and
   no-store/noindex/no-referrer protections. API article.url remains unchanged;
   advertising stays inactive/collapsed. No API/schema/migration, quota, refresh
   activation, campaign or tracking change is included.
8. Verify populated home/topic/publisher/story/handoff and long Unicode/state
   fixtures at 360/768/1440px and 200% zoom. Check real colour/state contrast,
   keyboard navigation, focus, horizontal topic scrolling, all density choices,
   no-JavaScript content/default/manual continuation and no-image behavior. Run
   frontend lint, types, formatting, contracts, tests and production build, then
   production HTTP regression checks using owned fixtures. Record current source
   hashes and results separately; never seed development data for visual evidence.

**Done when:** All existing public route families share the news-wire visual
language; density controls work accessibly; navigation and cluster rows use real
API data without per-cluster request growth; handoff behavior remains covered by
its regression suite. New populated previews and verification identify actual
pass/fail/pending results. Browser sandbox failures, the five current dynamic404
no-JavaScript failures and earlier acceptance/security/performance gaps remain
explicit until verified fixed; a component preview cannot clear a runtime 404 case.
Search in 7.5 reuses the revised components. No earlier milestone is reopened or
retroactively marked as implementing this revision.

## Stage 7.5 — Search and publisher autocomplete

**Status:** Implemented locally; [verification](docs/phase-7-stage-7.5.md) and
[ADR 0015](docs/adr/0015-public-search-and-publisher-autocomplete.md) record the
native GET form, server results, exact query/filter/cursor navigation and
progressive publisher combobox. P7-05 component/HTTP evidence is local; browser
and inherited phase gates remain pending. Next is 7.6.

**Primary files:** Search route/form, publisher selector, client operations and tests.

Render initial search results on the server from URL query/filter state. Match API validation and query language without implementing a competing search algorithm. Provide a labelled native GET form; add accessible autocomplete as an enhancement. Debounce requests, cancel obsolete work and reject late responses. Respect the shared 30/minute search/autocomplete quota and Retry-After. Preserve filters in navigation and reset cursors when inputs change.

**Done when:** Tests cover valid/invalid/empty query states, Unicode, literal publisher prefixes, quoted/exclusion queries, stale responses, keyboard selection and rate-limit recovery. Query terms render as escaped text.

## Stage 7.6 — Pagination and progressive interaction

**Status:** Implemented locally; [verification](docs/phase-7-stage-7.6.md) and
[ADR 0016](docs/adr/0016-bounded-progressive-pagination.md) record bounded client
pagination across articles, stories, search and coverage, independent feed cursors,
explicit restart/retry and serial test verification. P7-06 component/HTTP evidence
is local; browser and inherited phase gates remain pending. Next is 7.7.

**Primary files:** Small client components, shared list state, pagination tests.

Implement load more with opaque cursors and stable item identity. Disable duplicate in-flight requests; cancel/reset on filter changes. Preserve order and de-duplicate IDs without claiming newly arriving records belong to the old snapshot. An expired/invalid cursor offers a clear restart from the first page; never silently combine two ranked snapshots. Bound retained client pages and define recovery when limits are reached. Keep the server-rendered first page and ordinary navigation/search functional without JavaScript.

**Done when:** Tests cover repeated clicks, failure/retry, filter navigation, expiry, new arrivals, stable focus and screen-reader loading/status announcements.

## Stage 7.7 — Tagged caching and signed refresh receiver

**Status:** Implemented locally; [verification](docs/phase-7-stages-7.7-7.8.md)
and [ADR 0017](docs/adr/0017-guarded-news-cache-and-global-update-banner.md) record
guarded tagged envelopes, exact-byte receiver authentication and 10 passing real
production cache/receiver cases. P7-07/P7-08 have local evidence; activation and
network/commit timing proof remain Stage 7.9. Earlier executed sections are unchanged.

**Primary files:** API fetch policies, `app/internal/revalidate/route.ts`, shared protocol fixtures and receiver tests.

Implement the exact existing Python signing protocol: HMAC-SHA256 over ASCII timestamp, a dot and raw body bytes. Verify actual sender header names, constant-time comparison and the 60-second timestamp window (including future timestamps). Bound body size and tags; require the sender's allowed scope grammar and 1–100 unique tags. Reject malformed signatures, encoding, JSON, methods and unauthorized scopes before invalidation. Keep secrets server-only; log no secrets/signatures. Define safe idempotent duplicate delivery behavior consistent with sender retries.

Tag all public cached dependencies from the 7.0 matrix. Select the installed framework's invalidation behavior that can satisfy the 15-second requirement; stale-while-revalidate semantics must not be mistaken for immediate freshness. Retain bounded TTL fallback and never cache polling/errors or carry expired cursor pages into new traversals. Keep backend delivery disabled until 7.9 passes.

**Done when:** Python-produced exact-byte fixtures verify in the receiver; tampered body, missing/wrong/expired/future signatures, oversized input and invalid tags cause no invalidation. Tests prove affected pages refresh and unrelated cached scopes retain their intended behavior.

## Stage 7.8 — New-headlines banner

**Status:** Implemented locally; [verification](docs/phase-7-stages-7.7-7.8.md)
records global-only checks, fixed displayed-feed baselines, visibility/cancellation,
backoff, explicit recovery and native whole-feed refresh. P7-09 has clock-controlled
evidence within the passing 347-test suite; live normal-path/browser timing remains
pending. Next is 7.9; backend delivery remains disabled.

**Primary files:** Polling client component, updates operation and fake-clock tests.

Start from the rendered article page's `meta.updates_version`, or an explicit `since=initial` baseline. Poll only supported scopes with no-store. Keep the displayed-feed baseline until the user refreshes; advancing it on every successful poll would lose unseen counts. Stop while hidden/unmounted, resume without request storms, and respect Retry-After/backoff. Invalid/expired versions require explicit baseline recovery. Do not promise scoped polling for filters the API does not support.

Announce “N new headlines” through a polite live region without moving focus. Clicking refresh resets pagination and replaces the feed/baseline consistently. Do not auto-insert rows while the reader is browsing.

**Done when:** Clock-controlled tests prove counts, hidden-tab suspension, cleanup, no overlapping polls, recovery and focus preservation. Under healthy conditions the visible tab can announce new content within 60 seconds.

## Stage 7.9 — Network boundary and live refresh proof

**Status:** Implemented and verified locally; [report](docs/phase-7-stage-7.9.md)
and [ADR 0018](docs/adr/0018-isolated-ingress-and-live-refresh-proof.md) record the
standalone protected ingress, authentication-gated fixture activation and 11 passing
real cross-process cases with verified cleanup. P7-10/P7-11 meet local timing bounds
(server <=11.217s, visible banner <=34.091s). Current environment delivery remains
disabled; hosted/full phase acceptance is not claimed. Next is 7.10.

**Primary files:** Minimal nginx configuration, isolated Compose acceptance stack, receiver/sender integration tests and operator instructions.

Create a local same-origin public ingress that denies `/internal/*` with 403 while the worker can reach the receiver through the internal network. Prevent public bypass through an exposed frontend port in the tested exposure profile. Keep ordinary development topology explicitly separate. Do not provision AWS or silently enable delivery on the existing stack.

In a disposable fixture stack, configure matching secrets and enable delivery only after receiver authentication and public denial pass. Drive fixture ingestion through the normal commit/dispatcher path. Record commit, webhook receipt, next category-page response and visible-banner timestamps. Prove the new article is server-visible within 15 seconds and announced within 60 seconds; verify rollback sends nothing, burst debouncing, retry/recovery and secret/configuration failure. Fetch publisher data only through mocked fixtures.

**Done when:** Real cross-process HTTP evidence meets timing and isolation requirements. Document activation/disable steps for operators; actual environment activation remains separately recorded. Do not assume production networking is safe merely because the local proxy passed.

## Stage 7.10 — Local acceptance, accessibility and performance

**Status (2026-11-16):** Acceptance tooling implemented locally. See
[verification](docs/phase-7-verification.md) and [ADR 0019](docs/adr/0019-public-frontend-acceptance-and-handoff.md)
for reproducible commands, exact required-case gates, raw measurements and the
disposition of failures/manual checks. Full acceptance is not inferred from
implementation; inherited and hosted/owner gates remain recorded separately.

**Primary files:** Playwright/axe configuration, seeded E2E runner, local commands, workflow definitions and proposed `docs/phase-7-verification.md`.

Pin browser/testing dependencies and provide Windows and Bash commands using an isolated stack with disposable PostgreSQL/Redis and no development volumes. Serialize expensive builds, browsers and backend suites on this memory-constrained machine; clean up only owned test resources. Retain earlier Phase 3–6 mandatory acceptance gates.

Run frontend lint, types, formatting, unit tests, production build and dependency audit; relevant backend/contract checks and full mandatory integration acceptance; then E2E against the production-mode frontend. Cover all routes including the branded handoff, JavaScript-disabled core content/manual continuation, outbound links, pagination/search recovery, API failure states, internal denial, real refresh and polling. Run axe, keyboard/manual assistive-technology checks and responsive/zoom review.

Measure representative seeded pages with recorded mobile Lighthouse settings: Performance >=90, Accessibility >=95, CLS <0.1. Record hardware, dataset, cache state, repetitions and raw reports. API performance failures remain visible even when frontend scores pass. Store required case IDs and pass/fail/skip evidence; no skipped required case can count as acceptance. Add E2E to existing local/workflow tooling, recording hosted execution as pending.

**Done when:** All required local outcomes are recorded with revision and reproducible commands; failures have explicit disposition, not fabricated passes. Browser/tool availability failures remain pending manual/automated checks.

## Stage 7.11 — Handoff and phase acceptance

**Status (2026-11-16):** [Consumer/operator handoff](docs/phase-7-handoff.md)
delivered locally with migration prerequisites, configuration, startup, acceptance,
owned cleanup, refresh activation/disable, rollback and diagnosis. Formal sign-off
remains pending until the verification ledger's outstanding gates are resolved.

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
| C1 | 7.4a + 7.4b | Define the brand/design system first, then reuse it for handoff; deliver this batch before search |
| C2 | 7.4c | Apply the owner news-wire revision after C1; share tokens, topic bar, density and cluster-row work in this stage |
| D | 7.5 + 7.6 | Search/filter and cursor state reuse the news-wire UI and handoff helper after C2 |
| E | 7.7 + 7.8 | Cache refresh and banner logic can develop independently after their prerequisites; delivery stays disabled |
| F | 7.9 | Integrate and verify network/authentication before enabling test delivery |
| G | 7.10 + 7.11 | Collect final evidence and prepare handoff together; do not close acceptance before results exist |

Receiver protocol tests in 7.7 may start alongside page work after B; final tag coverage waits for C/D. Do not combine security activation with an unverified receiver, or postpone pagination/error tests until the final batch. Batching is an implementation grouping, not authorization to spawn agents or run resource-heavy suites concurrently.

## Added acceptance cases for the owner scope update

- **P7-16:** Modern visual system across all existing routes, populated viewport/zoom
  previews and original NaijaNews branding; preserve accessible/no-image behavior.
- **P7-17:** ID-resolved branded handoff on every headline surface, safe manual and
  automatic continuation, no arbitrary redirect destination, quota/error handling,
  no-store/noindex/no-referrer and timer cleanup/visibility/Back behavior.
- **P7-18:** Ad-slot boundary stays inactive now; future ad failure never blocks
  Continue or exceeds the selected quality cap. No ad SDK/tracking is enabled.

P7-16 visual implementation and automated component/contrast checks are delivered
locally in 7.4a; manual visual/zoom acceptance remains pending. P7-17/P7-18 are
implemented locally in 7.4b, with browser transition review and the missing-handoff
no-JavaScript 404 case pending. These augment P7-01 through P7-15 without rewriting historical evidence
or waiving the current dynamic404/browser gates.

## Added acceptance cases for Stage 7.4c

- **P7-19:** News-wire layout, exact interface palette and local typography across
  all public pages/handoff/states, with populated responsive/zoom/contrast review;
  Phase 6 icon rules, no-image behavior and source attribution are preserved.
- **P7-20:** Compact/Cosy/Comfortable choices work with accessible selection and
  stable focus; the no-JavaScript Cosy default and API ordering/cursors/content
  remain intact. Preference persistence, if present, tolerates unavailable storage.
- **P7-21:** Topic links resolve real API data; cluster rows show actual source
  identities/counts and retain paginated Compare navigation without an initial
  coverage request per cluster. Existing safe handoff/manual/automatic behavior
  and headers pass their regression checks with advertising inactive.

These cases have 7.4c implementation and local component/HTTP evidence; browser
visual/zoom/assistive acceptance remains pending. They supplement P7-01 through
P7-18 without rewriting completed-stage evidence or clearing inherited failures.
