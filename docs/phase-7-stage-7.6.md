# Stage 7.6 - Bounded pagination and progressive interaction

Date: 2026-11-15. Base: 9770b0e plus this uncommitted implementation.
[ADR 0016](adr/0016-bounded-progressive-pagination.md) records the cursor, retention,
focus and retry decisions. P7-06 has local component/HTTP evidence; browser and
formal phase acceptance remain pending. Executed stage descriptions and previous
reports/evidence remain unchanged.

## Implemented behavior

- Explicit Load more controls enhance articles on home/category/tag/publisher
  pages, ranked top stories, search results and story coverage. Initial content
  and ordinary Next page/Back links remain visible server HTML without JavaScript.
  The same news-wire row components, safe source links and category icons render
  before and after hydration. No request occurs on mount or automatic scrolling.
- Latest articles use frontend cursor and ranked stories use stories_cursor on
  home/category/tag routes. Each maps only to its owning API endpoint's cursor.
  Native links preserve the other section's server URL token. Publisher/coverage
  remain cursor-only; search retains exact q/category/publisher/cursor semantics.
  The new parameter is a frontend route contract, not a v1 API schema change.
- A generated-type scope binds each request to operation/filters/story identity.
  Changed filters, cursor/seed IDs or server timestamp reset retained state and
  abort obsolete work. Generation checks reject late responses even if a transport
  ignores abort. Density re-renders preserve the same traversal. Coverage rejects
  wrong-story bodies or foreign members.
- ID deduplication preserves first-seen data, API order and existing row nodes.
  No first-page refetch, re-ranking, automatic arrival insertion or old/new ranked
  snapshot merge occurs. A new server seed replaces previously retained pages.
- Each list retains at most five API pages, 100 articles or 50 stories, including
  its initial page. Empty/duplicate pages still count toward the page bound.
  An over-cap incoming page is rejected whole; no old rows are evicted and no
  incoming page is silently truncated. Next page continues using the unconsumed
  cursor in a fresh bounded view; it does not promise a fresh ranked snapshot.
- A synchronous in-flight guard blocks repeated clicks before render. The native
  Next link also blocks duplicate continuation during loading/cooldown. Back/
  restart cancels work; a retained tab is returned to a usable idle state.
  Load more stays mounted and focusable with aria-disabled after loading/end/
  expiry/bounds. Polite atomic status text is outside the busy row container.
- Cursor expiry, repeating token sequences, missing resources or uncertain contracts
  stop enhancement, preserve displayed reports and offer explicit first-page
  restart. There is no silent fallback to new first-page data. Transient failures
  allow an explicit retry of the same unconsumed token.
- 429/503 use Retry-After and a shared browser-memory public-read cooldown, also
  pausing the existing search/autocomplete gate. Timer expiry only enables manual
  retry. No background page retry, storage, history collection, tracking, quota
  override or worker-local limiter fallback is introduced.
- Native navigation starts a new server view; other sections preserve their server
  URL cursors, not their accumulated in-memory pages. Search remains explicit-submit
  GET; no article query typeahead, banner/polling, tagged cache or receiver is enabled.

No backend/model/query/schema, migration, OpenAPI/types, dependency, font, image or
publisher-handoff behavior changes. All HTTP API access remains in the fixed typed
client. No existing data or API eligibility/ranking/arrival protocol is changed.

## Verification

| Check | Actual result |
|---|---|
| Existing route/read/search/news-wire targeted suite | 57 passed in four files; 14.25s |
| Initial new pagination suite | 22 passed in three files; 12.44s, before the final cleanup test |
| Final complete frontend suite | 267 passed in 21 files; zero failures/skips; one worker; 148.96s |
| New tests | 23: 14 progressive-list cases, five scope/identity/cursor cases, four independent server-route cases |
| Lint / strict types / formatting / contracts | Passed |
| Production build | Next 16.4.3 passed; seven public route families remain dynamic |
| Production HTTP fixtures | 53 cases completed: 48 pass and five inherited dynamic404 visibility failures; runner exits 1 |
| Native cursor proof | Independent article/story next links, correct scoped API paths, invalid/repeated token handling, preserved read counts and 45 visible coverage reports |
| Offline previews | 20 populated pages plus index, including independent feed cursors and search continuation; local font embedded, no scripts/images/remote assets |
| Browser review | Pending: helper_sandbox_lock_failed / SetNamedSecurityInfoW error 5 before startup |
| Backend / aggregate CI / audit | Not rerun: no backend/dependency change; existing performance/security/hosted/owner gates remain open |

The first full run passed 266/267; a cleanup assertion counted framework timers as
well as the pagination reminder. The revised test captures the owned Retry-After
timer and verifies that unmount clears it and sends no retry.

A subsequent default-concurrency run passed 232 tests in 19 files but two workers
failed to start for search-state/route-state tests. Vitest reported two unhandled
worker-startup timeouts and exited 1; that partial run is not acceptance.
At the resource check, the 16 GiB host had roughly 550 MiB free. No unrelated host
process was stopped. Vitest now defaults to maxWorkers 1/fileParallelism false.
The final bounded run passed all 267 tests in all 21 files. No skipped tests or
new lint suppressions were used. Early implementation syntax/generated-type
errors were corrected before this final verification.

[Current HTTP evidence](evidence/phase7/stage7.6/http-smoke.json) records source/
asset hashes, statuses, headers and actual API request paths. The runner owns a
loopback fixture API and temporary production Next process; both stop in finally.
No real publisher, development PostgreSQL/Redis fixture, migration or seed is used.
Old 7.4a/b/c and 7.5 evidence remains unchanged.

[Offline review](evidence/phase7/stage7.6/preview/index.html) includes
[independent native feed cursors](evidence/phase7/stage7.6/preview/pagination.html)
and [search continuation](evidence/phase7/stage7.6/preview/search-pagination.html).
These are static component/built-CSS previews with manual viewport/zoom controls.
They do not execute Load more or prove live browser/assistive behavior. Interaction
is covered by component tests. The missing-page example is not proof that the
framework's failing dynamic404 response is visible without scripts.

From frontend:

```powershell
corepack pnpm lint
corepack pnpm typecheck
corepack pnpm format:check
corepack pnpm contracts:check
corepack pnpm test
corepack pnpm build
corepack pnpm preview:ui 7.6
```

From the repository root:

```powershell
python infra/scripts/smoke-frontend-pages.py --stage 7.6
python -m ruff check infra/scripts/smoke-frontend-pages.py
python -m ruff format --check infra/scripts/smoke-frontend-pages.py
```

## Rollout and remaining gates

Only frontend was temporarily stopped to free its development-server memory for
the serialized checks, then recreated from the existing image/current src bind
with docker compose up -d --no-deps --force-recreate frontend. No image rebuild was
necessary: dependencies, configuration and public assets are unchanged. API,
workers, beat, databases and volumes remain running; no unrelated process,
container/image/volume pruning or data modification occurred. Live HTTP 200 checks
confirm the homepage/Cosy server view, native search form/protective headers and
rejection of stories_cursor on publisher routes, with no-store and no framework
error document. Interactive loading is verified in fixtures, not seeded live data.

The five inherited no-JavaScript dynamic404 failures remain explicit, alongside
browser/zoom/keyboard/assistive review, earlier search performance/moderate advisory,
hosted CI/no remote and owner sign-off. The existing Phase 5 migration/data rollout
prerequisite recorded in 7.5 is not changed by frontend pagination. No full make ci,
Lighthouse/axe, CLS measurement, real browser interaction or final phase acceptance
is claimed. No Git commit/push or refresh/ad activation was performed.
Next is 7.7 tagged caching and the signed refresh receiver; delivery stays disabled
until its later network-boundary proof.
