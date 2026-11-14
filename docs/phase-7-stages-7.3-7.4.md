# Stages 7.3-7.4 - Public news pages

Date: 2026-11-14. Base commit: `1d04299` on `feat/phase-4-prerequisites`;
the working tree was clean at entry. The owner authorized these two stages together.
[The plan](../milestone7_plan.md) and [ADR 0012](adr/0012-public-frontend-integration.md)
control scope. These stages consume the existing Flask public API; no schema,
OpenAPI, generated-type, dependency, quota or database change is introduced.

## Delivered routes

| Web route | Server-side reads and behavior |
|---|---|
| `/` | Ranked top stories (10), chronological latest articles (20), category navigation |
| `/categories/[slug]` | Resolve category through bounded discovery; category applied to both sections |
| `/tags/[slug]` | Active tag detail; tag applied to both sections |
| `/stories/[id]` | Public story detail and 20-report coverage pages bound to that story ID |
| `/publishers/[slug]` | Active publisher detail and its chronological articles; no unsupported story publisher filter |

All pages use the existing generated-type API client and category-letter components.
Headline publisher/category/topic links navigate to the real new pages using response
metadata already present on each row; there are no per-card lookups. Top stories
retain the API's selected lead, rank, count and order, even when a lead's own
categories differ from the member that matched the filter. The UI does not
reimplement eligibility, filtering or ranking. Story counts use publisher_count,
not the short preview array or current coverage page length.

Latest articles and story coverage have ordinary server-rendered next-page links.
A single opaque cursor is carried in the URL and encoded with URLSearchParams.
Home/category/tag continuation changes only the latest section; top stories retain
the first ranked section. Publisher continuation preserves its publisher filter;
story continuation retains its story ID. The final page offers a restart without a
spurious next link. These pages do not accumulate browser rows or merge snapshots;
interactive load-more remains Stage 7.6.

Each list uses one request-loader time snapshot for all relative/absolute timestamps.
Publisher and lead/source links retain new-tab labels and noopener/noreferrer.
Category icons use the article/lead's ordered category and NN fallback; no publisher
images, SVG, bitmap or remote font requests are added.

## Discovery, errors and metadata

Category lookup follows at most ten pages of 100 records, detects repeated cursors,
and only declares absence after complete exhaustion. Discovery failure, expiry,
rate limiting or reaching the bound is an unavailable lookup. Tags/publishers use
their direct slug resources; only an explicit API404 problem with code not_found
is interpreted as missing/inactive. Proxy404 HTML and other dependency errors stay
unavailable. Syntax-invalid route slugs/IDs are rejected; unsupported unsafe numeric
story IDs are shown as unavailable without rounding or issuing an API request.

Top-story, latest-article and navigation failures are independent. A successful
section remains visible; failed sections show availability/retry guidance rather
than an empty list. Genuine empty lists remain valid. Invalid/expired/wrong-story
cursors offer a first-page restart without silently mixing traversals. Unknown or
repeated web query keys receive labelled feedback and are not forwarded to Flask.
There are no automatic request retries or limiter exceptions.

React cache wrappers use primitive arguments to share the same reads and errors
between metadata and page rendering within a request. They do not persist news
across requests. The category resolver and navigation use the identical explicit
undefined first-page argument so their discovery reads are shared. All underlying
API calls remain no-store; tagged caching and the refresh receiver remain Stage 7.7.

Metadata supplies resource titles/descriptions and canonical URLs without cursors.
Only the configured SITE_URL origin supplies canonical URLs; Host headers are not
trusted. Missing configuration omits the canonical rather than inventing a domain;
invalid configuration fails metadata generation. Failure/query-error responses are
noindex, and completely unavailable feeds use generic availability metadata.
Missing/inactive resources call Next notFound and receive HTTP404/noindex. The
custom 404 view is present in the RSC payload, but the installed framework does not
render it as visible HTML for dynamic missing resources; see the retained failure below. API dependency failures use a labelled unavailable page/section (HTTP200
with noindex), not a fabricated404 or a claim of upstream503 propagation.

Next's htmlLimitedBots is set to match all user agents, resolving metadata before
streaming. This intentionally trades earlier loading display for reliable missing-
resource HTTP404 and metadata in the initial response. The production smoke check
verifies that news is outside script payloads/hidden Suspense content. The root
loading.tsx streaming boundary is removed because longer coverage pages otherwise
arrived hidden until JavaScript revealed them; the shared LoadingState component
remains for subsequent interactive UI. Cold requests wait for server content. This refines
ADR0012's existing no-JavaScript/404 requirement without changing the Flask API.

## Running and verification

Configure frontend host development in `frontend/.env.local` (Next does not load
the root .env automatically):

```dotenv
API_INTERNAL_URL=http://127.0.0.1:5000
NEXT_PUBLIC_API_URL=http://127.0.0.1:5000
SITE_URL=http://localhost:3000
```

Compose passes SITE_URL from root .env, with a localhost development default.
Use the real trusted public origin when deploying. Existing running containers
were not restarted or rebuilt by this task. The recorded development database
rollout through c510001/c650001 remains an operator prerequisite; do not run
truncating backend test fixtures against it. A new frontend image/restart is needed
to apply changed Next configuration/environment when rolling this code out.

From frontend, use the pinned pnpm 9.12.2:

```powershell
corepack pnpm exec vitest run --maxWorkers=1
corepack pnpm lint
corepack pnpm typecheck
corepack pnpm format:check
corepack pnpm contracts:check
corepack pnpm build
```

From the repository root, after the production build:

```powershell
python infra/scripts/smoke-frontend-pages.py
```

The smoke runner starts an owned loopback fixture API and production Next process
on ephemeral ports, loads fixtures from the existing typed fixture source, exercises
SSR/protocol cases and stops both processes in finally. It does not use development
PostgreSQL/Redis, real publisher HTTP, external credentials, Docker volumes or AWS.
It is a production SSR/protocol smoke, not the later seeded Compose browser suite.

## Results and remaining acceptance

| Check | Result |
|---|---|
| Frontend tests | 142 cases passed across 11 files in the final run; zero failures/skips; 125.14s |
| Static/build | ESLint, strict TypeScript, formatting and Next 16.4.3 production build passed |
| Contract/dependencies | contracts:check passed; existing OpenAPI, both generated contract artifacts and lockfile unchanged |
| Production HTTP smoke | 14 cases completed; 10 passed, four known dynamic404 visible-shell failures; exits1; 45 coverage reports visible without script execution |
| Request-scoped reuse | Home/category/publisher3 API reads, tag4, story2 per response; metadata does not duplicate them |
| Security/protocol smoke | no-store HTML, trusted canonicals despite spoofed Host, no image assets, correct404/noindex and cursor/error recovery |
| Python runner | Ruff lint/format passed; owned fixture API/server always stopped |
| Dependency audit |605 dependencies; one existing moderate minimatch GHSA-g3hv-75wg-m249; zero high/critical; exit1 |
| Browser visual/zoom | Pending due to Windows sandbox startup error |
| Backend/hosted | Backend unchanged, suite not rerun; hosted CI and remote configuration remain pending |

[Retained production evidence](evidence/phase7/stages7.3-7.4/http-smoke.json)
records every route, HTTP status, API request identity, visible-shell outcome and
nonzero gate result. Raw diagnostic HTML and server logs remain under ignored
backend/test-results, including the failing response shape. The runner also
checks current coverage IDs against all 45 independent fixture IDs.

The first full unit run passed 137/140; three failures were ambiguous link assertions
matching both a source link and the comparison link. Assertions now select the
intended accessible name, and the full 142-case run passed after additional edge
coverage. Lint identified Date.now in synchronous view rendering; snapshots now
come from request loaders. Production smoke first exposed duplicate category
reads caused by cache() argument shape differences; normalization removed that
extra read. The visibility check then exposed hidden streamed coverage; removing
the root loading boundary fixed successful news pages. Four dynamic404 shell cases
still fail and remain recorded rather than silently excluded.

P7-03/P7-04 page/lookup/coverage unit tests retain earlier frontend cases. Browser visual/zoom review, axe,
Lighthouse, full seeded Compose E2E and refresh timing remain later/pending gates.


Browser connection failed before opening a page: Windows sandbox initialization
reported helper_sandbox_lock_failed / SetNamedSecurityInfoW error5. No visual pass
is claimed. Existing Phase4/5 failed performance gates, Phase6 visual review,
hosted CI/no remote, owner sign-off and the existing moderate dependency advisory
remain open. No live migration, publisher ingestion, refresh activation, AWS action,
commit or push was performed.

## Known failing framework acceptance

The production check reproduced a blank no-JavaScript dynamic404 response: status
and robots are correct, but the error body contains only scripts/hidden content;
custom not-found UI appears in the RSC hydration payload. Returning noindex metadata
without throwing there did not fix the underlying page-notFound behavior. The
[upstream issue95613](https://github.com/vercel/next.js/issues/95613) describes the
same response shape (a user report, not proof of a framework fix). No version bump
or node_modules patch was made. Successful public news/coverage HTML works without
script execution; dynamic missing-resource error pages do not yet meet that goal.

The smoke runner records these four known failures alongside the valid cases and
exits1. Do not count P7-03/P7-04 no-JavaScript error-page acceptance as passed.
A follow-up must reproduce on a supported framework patch or supply a reviewed
application remedy, then pass these unchanged visibility checks before sign-off.

Final documentation checks resolved 147 local links/anchors. All 21 normalized source
hashes in the retained production report matched the working source snapshot.
Existing OpenAPI, generated TypeScript/runtime contract and dependency lockfile
were compared with HEAD and are unchanged. The final full suite ran after the
metadata recovery changes. Root loading removal and request reuse are covered by
the production HTML checks; four dynamic404 visibility failures still prevent a
clean acceptance result. A passing build/unit suite does not override those cases.
