# Stage 7.4b - Branded publisher handoff

Date: 2026-11-15. Base: `96af00db302fec5d98781889f7ac9fe8d094b20f`, plus the
previously authorized, uncommitted 7.4a implementation and planning documents.
The owner requested 7.4b. Implementation is local; browser and formal phase
acceptance remain pending. [ADR 0013](adr/0013-modern-ui-and-branded-publisher-handoff.md)
governs the journey.

## Delivered behavior

- All latest/headline rows, top-story leads, story leads and coverage headlines
  use `lib/article-link.ts` to open `/out/<article-id>` in a new tab with
  `noopener noreferrer`. Publisher website links remain direct website links.
  The helper is ready for search results in 7.5.
- The server uses the existing typed public article-detail operation and generated
  API types, with no-store, omitted credentials, redirects disabled and the existing
  five-second transport timeout. It checks that the returned article ID matches.
  Only a positive canonical safe-integer ID is accepted. Every query parameter,
  including url/next/returnTo and repeated parameters, is rejected before API access.
  No publisher request, URL proxy, new backend endpoint or quota exemption exists.
- The handoff displays original NN/NaijaNews branding, category letters, headline,
  publisher and destination hostname. Continue now is an ordinary server-rendered
  link available immediately; it stays in this tab and suppresses referrers.
  No JavaScript is required for manual continuation; no meta-refresh is installed.
- Automatic navigation uses location.replace after two painted/visible seconds.
  Two animation frames allow branding to paint before timing starts. Hidden time
  does not count. Stop and manual continuation cancel the timer; Stop keeps its
  button mounted and keyboard focus intact, with aria-disabled after cancellation.
  Status changes do not announce countdown ticks or move focus.
- Unmount/pagehide clears pending frames/timers. Back/forward navigation entries and
  persisted pageshow keep automatic navigation stopped. Restored pages never resume
  automatically or replay advertising; an ordinary fresh request resolves public
  eligibility again. A restored page offers manual continuation only. The client
  also refuses automatic navigation from server-rendered data older than 60 seconds
  (or a clock more than 60 seconds ahead), covering delayed hydration and long
  hidden intervals. This is a quality guard, not a cache or eligibility override.
- The route is dynamic and supplies Cache-Control no-store, X-Robots-Tag
  noindex/nofollow, Referrer-Policy no-referrer and matching metadata. It has no
  sitemap entry. Invalid/unsafe API responses, identity mismatch, hidden/missing
  articles and API failures never supply a Continue link or timer. 429/503 retain
  Retry-After guidance with no retries or automatic polling.
- HandoffAdSlot is optional and collapsed in the application. Future reviewed
  content gets a labelled, dimension-reserving boundary; it cannot control timing.
  The fixed two-second transition is bounded by the five-second UI quality cap.
  No campaign configuration, SDK, tracking, billing, paid delivery, environment
  switch or operational-setting schema is introduced.

API article.url, OpenAPI/generated contracts, dependency versions/lockfile,
backend eligibility, quotas, cache protocols and migrations remain unchanged.
No image storage or publisher image URLs return.

## Evidence and reproduction

[Production HTTP evidence](evidence/phase7/stage7.4b/http-smoke.json) records source
hashes, actual headers, statuses, API request paths and visible-shell outcomes.
[Offline review](evidence/phase7/stage7.4b/preview/index.html) includes a
[populated handoff](evidence/phase7/stage7.4b/preview/handoff.html). It renders actual
components and production CSS without client scripts: Continue is manual, the
content is fictional, and it is not evidence of a successful browser transition.
The preview uses the inherited 360/768/1440px review controls. Original 7.4a
artifacts are preserved as historical evidence, not regenerated in place.

From frontend:

```powershell
corepack pnpm lint
corepack pnpm typecheck
corepack pnpm format:check
corepack pnpm contracts:check
corepack pnpm test
corepack pnpm build
corepack pnpm preview:ui 7.4b
```

From the repository root:

```powershell
python infra/scripts/smoke-frontend-pages.py --stage 7.4b
python -m ruff check infra/scripts/smoke-frontend-pages.py
python -m ruff format --check infra/scripts/smoke-frontend-pages.py
```

| Check | Actual result |
|---|---|
| Frontend suite | 185 passed in 14 files, zero failures/skips; 46.83s final full run |
| Added handoff tests | 37 passing: timer/paint/visibility/cancel/manual/Back/unmount/focus, no-JS markup, inactive ads, ID/query/URL/identity/errors and all headline surfaces |
| Lint / strict types / formatting | Passed |
| Contract check | Passed; API artifacts unchanged |
| Production build | Next 16.4.3 passed; `/out/[id]` is dynamic |
| Production fixture HTTP | 26 cases completed: 21 pass, five visible-404 failures; exit 1 retained; 45 visible coverage reports and request-scoped read reuse preserved |
| Handoff success HTTP | Visible branding/headline/hostname/manual Continue without JavaScript; exactly one API detail read; no-store/noindex/no-referrer headers |
| Handoff error HTTP | Invalid/unsafe/repeated query/ID, 429/503, unsafe destination and wrong response ID have no continuation; missing article returns 404 with expected headers but no visible shell |
| Offline preview | 12 pages plus review index, with built CSS and no remote styles/assets/scripts |
| Browser transition / viewport / zoom / keyboard visual review | Pending: browser tool fails Windows sandbox startup with helper_sandbox_lock_failed / SetNamedSecurityInfoW error 5 |
| Dependency audit | Not rerun; no dependency/lockfile change. The 7.4a finding (one moderate minimatch advisory, audit exit 1) remains open |
| Backend / hosted CI | No backend runtime change; backend suite and full make ci not rerun; hosted CI/no remote and owner sign-off remain pending |

Initial targeted tests exposed an unresolved nested async page during static unit
rendering; the route now awaits its server function before returning its view.
Other initial assertions assumed contiguous brand HTML, exact animation-frame
alignment and four title-matching links without excluding Compare coverage. Those
assertions were corrected to test rendered content and actual headline surfaces.
The final suite passes; production HTTP independently verifies the server view.
Lint also required moving the document timestamp into the async server read;
components receive that value as a prop without an impure render-time clock read.
A final focus refinement keeps Stop mounted after cancellation; tests verify the
focused button remains focused. The stale-page test verifies both delayed
hydration and a long hidden interval require manual continuation. An intermediate
fake-clock setup accidentally replaced performance with a string, causing eight
test failures; the setup was corrected and the targeted lifecycle suite passes.

The HTTP runner uses an owned loopback fixture API and temporary production Next
process. Publisher destinations are local placeholders and are never fetched.
No real publisher, development database or Redis fixture is used. Both owned
processes are stopped in finally. The extra article lookup still counts toward
the existing shared public socket-IP quota in real operation; no bypass or
worker-local fallback is added. Mocked 429/503 evidence demonstrates handling,
not a new measurement of the live limiter.

## Rollout and remaining gates

The development Compose frontend requires a rebuild because next.config.ts is
copied into its image; only src is bind-mounted. The image was rebuilt with the
frozen lockfile and only frontend recreated. Live HTTP 200 checks verify the
modern homepage plus invalid-ID/injected-destination error views with no-store,
noindex/no-referrer and no Continue link. No development data was loaded or
modified. Reproduce the rollout with:

```powershell
docker compose build frontend
docker compose up -d --no-deps frontend
```

The four inherited dynamic notFound responses and new missing-handoff response
have HTTP 404/noindex but their error view is absent from no-JavaScript HTML in
this Next.js version. All five remain failing gates; no clean aggregate acceptance
is claimed. Browser transition/destination verification is pending the sandbox
repair. Later axe/Lighthouse/seeded E2E, earlier performance/security findings,
hosted CI and owner sign-off remain open. Advertising remains inactive. Next
implementation is 7.5 search.
