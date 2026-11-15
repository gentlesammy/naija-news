# Stage 7.5 - Search and publisher autocomplete

Date: 2026-11-15. Base: 162c569 plus this uncommitted implementation. The owner
requested 7.5. Implementation is local; browser and formal acceptance remain
pending. [ADR 0015](adr/0015-public-search-and-publisher-autocomplete.md) records
the server/client, query-validation and quota decisions. P7-05 has component and
HTTP evidence; live browser/assistive review remains pending.

## Delivered behavior

- Search is now a working primary-navigation destination. The dynamic /search page
  uses the Stage 7.4c news-wire components, local font, density controls, category
  letters and safe ID-based publisher handoff.
- A labelled native GET form has q, category and publisher fields. Without scripts,
  readers can search, type a known publisher short name, select a category, follow
  ordinary next-page links and restart expired results. The initial page makes one
  category read and no dedicated query call. Submitting a valid search makes one
  category read plus one typed search request; no article per-card reads are added.
- URL state rejects unknown/repeated keys, invalid slugs, normalized text bounds/
  controls and malformed cursor syntax in API-compatible structural/text/cursor
  order. NFC and Python's whitespace set are used only to check the 2-200 code-point
  bound. Raw submitted q stays unchanged across requests and links. Quotes, exclusions,
  OR, literal publisher prefixes and SQL-dependent errors stay backend decisions.
- Empty optional filter fields are omitted from API calls. A selected category
  outside the first navigation page remains a literal slug option, without claiming
  it is absent or inventing a name. API 404 filter errors show correction guidance
  on the search page. No database taxonomy or API contract is changed.
- Existing ranking is displayed in API order. Next/restart links retain exact q and
  both filters through URLSearchParams. The form has no cursor input, so edited
  searches start fresh. Expired cursors show an explicit cursor-free recovery and
  no old result rows; no restarted snapshots are silently appended.
- Publisher autocomplete is a progressive enhancement beside the native publisher
  field. Its separate, nameless combobox uses only the fixed public publishers
  client operation with limit 5; selecting a result copies the canonical slug.
  It does not send a typed publisher name as an article-search operator.
- Requests debounce for 400 ms and start at least two seconds apart in browser-module
  memory. Abort cancels obsolete work; a generation guard rejects late responses
  even if a transport ignores abort. Escape/blur/unmount/selection clear work.
  Arrow keys wrap, Enter selects, pointer selection retains input focus, and the
  active option scrolls into view. Matching hydration keeps the native fallback.
- 429/503 Retry-After blocks autocomplete across edited queries. Search-page errors
  initialize the same cooldown. Expiry enables manual retry only; it sends no
  automatic request. Numeric waits are bounded safely for browser timers. Missing
  Retry-After uses 60 seconds for 429 and five for 503. The actual shared 30/minute
  socket-IP quota remains the API's authority; UI pacing is not a local fallback
  or guarantee across tabs, native submissions and server traffic.
- Search HTML is no-store/noindex/nofollow/no-referrer. All API reads stay
  unconditional no-store, with omitted credentials and redirects disabled.
  Queries/names/articles render as escaped text. No tracking, storage, private
  origin exposure, query response cache or ad activation is introduced.

This stage adds explicit-submit article search, not live article search per
keystroke. Interactive load-more remains 7.6; polling, cached tags and signed refresh
remain later stages. Flask/PostgreSQL, schemas/types/OpenAPI, quotas, migrations and
dependency/lockfile versions remain unchanged. No publisher images return.

## Verification

| Check | Actual result |
|---|---|
| Targeted search/UI suite before refinements | 54 passed in four files; 34.79s |
| Final complete frontend suite | 244 passed in 18 files; zero failures/skips; 94.73s |
| New tests | 50: 24 URL/text/precedence cases, 16 server route cases, 10 autocomplete lifecycle/keyboard/pointer/quota cases |
| ESLint / TypeScript / formatting / contracts | Passed |
| Production build | Next 16.4.3 passed; /search is dynamic; existing public families retained |
| Production fixture HTTP | 44 cases completed: 39 pass, five inherited visible-404 failures; exit 1 retained |
| New search HTTP cases | 18 pass: initial form, Unicode/phrase/filter reads, next page, empty, invalid text/filter/cursor, 429/503, repeated/unknown parameters and XSS text |
| Existing HTTP regressions | 45 visible story coverage reports, original read counts, no-image behavior and handoff protection retained |
| Offline previews | 18 self-contained pages plus index, including search/results/form/empty/rate-limit and inherited densities/handoff; trusted local font embedded |
| Browser review | Pending: helper_sandbox_lock_failed / SetNamedSecurityInfoW error 5 before browser discovery |
| Live development frontend | HTTP 200 native form and invalid/repeated query states with protective headers; submitted q=Oyo shows the unavailable state |
| Read-only development migration check | flask db current reports c410001; Phase 5 search migration rollout remains pending |
| Backend / aggregate CI / audit | Not rerun: no backend or dependency change; earlier performance/security findings, hosted/no remote and owner sign-off remain open |

The final refinement run initially passed 242/243: the new blur-status assertion
read state before React flushed its update. Wrapping the native blur in act fixes
the test timing. A validation-order regression was added for combined bad text and
cursor syntax; the parser now matches structural, text, then cursor precedence.
The final 244-test suite passes. No new lint suppressions were added.

[Production HTTP evidence](evidence/phase7/stage7.5/http-smoke.json) records actual
statuses, headers, API paths and normalized source/font hashes. Old 7.4a/b/c
artifacts are unchanged. The runner owns a loopback fixture API and temporary
production Next process, stops both in finally, and never fetches publisher pages
or touches development PostgreSQL/Redis.

[Populated offline review](evidence/phase7/stage7.5/preview/index.html) includes
[search results](evidence/phase7/stage7.5/preview/search.html) and
[the native form](evidence/phase7/stage7.5/preview/search-idle.html). The static
preview does not execute autocomplete or navigate real searches; it is for layout
review. Component/fake-clock tests exercise the enhancement. Viewport selectors
and zoom instructions do not constitute a passing browser review.

Reproduce from frontend:

```powershell
corepack pnpm lint
corepack pnpm typecheck
corepack pnpm format:check
corepack pnpm contracts:check
corepack pnpm test
corepack pnpm build
corepack pnpm preview:ui 7.5
```

From the repository root:

```powershell
python infra/scripts/smoke-frontend-pages.py --stage 7.5
python -m ruff check infra/scripts/smoke-frontend-pages.py
python -m ruff format --check infra/scripts/smoke-frontend-pages.py
```

## Rollout and remaining work

The frontend image was rebuilt because next.config.ts supplies new search response
headers and only src is bind-mounted. Cached dependencies were reused. Only
frontend was recreated with docker compose up -d --no-deps frontend; no API, workers,
beat, database, data volume, migration or fixture seed change is performed.

Live GET checks confirm the initial form and invalid/repeated input views with\nno-store/noindex/no-referrer headers. A submitted Oyo query shows the unavailable\nstate. The read-only flask db current check confirms c410001; the application\nrequires the outstanding Phase 5 search schema. No migration was applied.\n\nExisting c510001/c650001 rollout and data/ingestion prerequisites remain owner/
operator work as recorded in earlier handoffs. Fixture verification proves the
frontend contract, not that the current development database has those migrations,
articles or healthy live search. The current public API is reused without bypasses.

The five inherited dynamic404 views, earlier API performance failures/moderate
dependency advisory, browser/assistive review, later axe/Lighthouse/seeded E2E,
hosted CI and owner sign-off remain open. No clean aggregate CI or full phase
acceptance is claimed. No commit or push was performed. Next is 7.6 pagination
and progressive interaction.
