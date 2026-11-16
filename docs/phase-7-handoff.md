# Phase 7 consumer and operator handoff

Date: 2026-11-16. Stages 7.0–7.11 are implemented locally. Delivery of code and
documentation does not establish phase acceptance. See [verification](phase-7-verification.md),
[case ledger](evidence/phase7/stage7.10/acceptance-ledger.json),
[ADR 0012](adr/0012-public-frontend-integration.md) and
[ADR 0019](adr/0019-public-frontend-acceptance-and-handoff.md).

## State and boundaries

| State | Meaning on this checkout |
|---|---|
| Implemented | Public routes, typed client, news-wire UI, handoff, search, progressive pagination, guarded cache, receiver, banner and isolated acceptance tooling |
| Locally verified | Only the recorded passing assertions in the verification and raw reports; required failures remain failures |
| Environment enabled | Signed delivery runs only temporarily inside the disposable proof; development delivery remains disabled |
| Live migration | Development remains at c410001; checkout head c650001 is exercised only on disposable test data |
| Hosted verified | Pending: no Git remote, PR or successful hosted run is established |
| Owner accepted | Pending: manual review and named correctness, performance and security findings remain open |

Flask is the API product; Next.js is a client. Routes stay thin Flask-Smorest
schema/service/schema adapters. Business transactions, classification, clustering
and search remain backend responsibilities. No publisher-image storage or image
fetching is reintroduced. Advertising remains inactive.

## Reader and consumer contract

| Public route | Behavior |
|---|---|
| `/` | Ranked top stories and chronological latest headlines; independent cursors |
| `/categories/[slug]` | The same two sections scoped to a real API category |
| `/tags/[slug]` | The same sections scoped to a public tag |
| `/stories/[id]` | Public lead, total reporting outlets and paginated coverage |
| `/publishers/[slug]` | Publisher identity/site attribution and filtered latest articles |
| `/search?q=…&category=…&publisher=…` | Native GET search, optional canonical filters, ranked API results |
| `/out/[id]` | Resolve a public article through the API, show branding, then continue to its validated publisher URL |

Only `frontend/src/lib/api/client.ts` performs API transport. `schema.d.ts` and
`response-contract.json` are generated from `docs/openapi/v1.json`; never add
handwritten API response types. `server.ts` supplies the private API origin.
Transport validates response contracts, problems, bounded input, timeouts and
safe integer IDs; failures stay distinct from empty data and public not_found.
The API's `article.url` remains the publisher URL for web/mobile consumers.

Category icons use the first article category, or the public story lead's first
category. NFC-normalize, uppercase, select the first two letter graphemes; fewer
than two letters use NN. Fixed dimensions and a deterministic slug palette avoid
layout shifts. Render plain text/CSS; image stays null, with no remote thumbnails,
SVG, canvas, media proxy or object storage. Category names remain readable text.

Headline links open the ID-based handoff in a new tab with noopener/noreferrer.
Continue uses that tab. The two-visible-second timer pauses while hidden, cancels
on Stop/manual navigation/unmount, and remains stopped on Back/restoration.
Manual Continue works without JavaScript. All handoff query parameters are
rejected; no caller can supply a destination. Search and handoff enforce no-store,
noindex and no-referrer. Future ads must preserve immediate continuation and the
bounded timer; no SDK, tracking, ad service or activation switch currently exists.

## Navigation, errors and freshness

Core content and native next-page links render on the server. Home/category/tag
use `cursor` for latest articles and `stories_cursor` for ranked stories, mapped
only to their own API cursor. Coverage/publisher/search use their supported
cursor and filters. Do not decode, alter or reuse signed cursors in another scope.
Load more preserves API order, first-seen IDs and focus, retaining at most five
pages / 100 articles / 50 stories. When full, use the native next-page link.

Invalid/expired/repeated cursors retain displayed rows and offer an explicit
restart; they do not silently merge a new first-page snapshot. Network errors
offer explicit recovery. Shared browser-memory Retry-After deadlines apply to
pagination and autocomplete; no automatic retry or quota exemption is added.
Search and publisher query share the backend 30/minute search allowance within
the 120/minute public socket-IP allowance. SSR traffic shares its upstream peer
identity. Forwarded headers do not create new identities; Redis failure fails
closed with 503. Capacity under real cold concurrency still needs review.

Home/category/tag poll the global `/updates` baseline every 45 seconds while
visible. Counts are global, not filtered-topic counts. Pause hidden work and honor
backoff; do not insert or reorder headlines automatically. A native Refresh
replaces both sections, cursors and the displayed baseline. Expired update state
offers explicit recovery. Search, publisher and coverage pages do not poll.

| Read | Frontend cache policy / tags |
|---|---|
| First-page article list | Guarded envelope, at most original API deadline / 60s; `articles` plus category/tag/publisher scope when present |
| First-page ranked stories | Guarded envelope, original deadline / 5s; `articles` plus emitted filter scopes |
| First-page story detail | Guarded envelope, original deadline / 5s; `articles`, `story:<id>` |
| Discovery/detail lookup, search, handoff, continuations, updates, errors | No-store |

Next cache never extends the origin's original Age/deadline. Validate freshness
outside the cache as well as on fill; stale/uncertain responses bypass it. There
is no emitted `stories` tag. Collection tags are accepted by the receiver but
currently not emitted by the backend; discovery therefore remains no-store.
HTML itself remains request-rendered/no-store. Health is not proof of news/schema
compatibility. Missing dynamic resources currently return real 404/noindex but
lack visible HTML without scripts: this remains a release blocker, not an outage
or a valid empty state.

## Configuration and normal startup

Use `.env.example`; replace every placeholder privately. Never print or commit
the resulting environment. Root `.env` is used by Compose; host Next also needs
its server settings in `frontend/.env.local`.

| Variable | Development example / requirement |
|---|---|
| `API_INTERNAL_URL` | `http://api:5000` inside Compose; host frontend `http://127.0.0.1:5000` |
| `NEXT_PUBLIC_API_URL` | Separate-port development `http://127.0.0.1:5000`; empty string behind same-origin nginx; rebuild when changing public build-time settings |
| `SITE_URL` | Trusted public canonical origin, e.g. `http://localhost:3000`; never derive from Host headers |
| `REVALIDATION_ENABLED` | `false` until receiver/network/rollout checks pass in the intended environment |
| `REVALIDATION_FRONTEND_ORIGIN` | Internal fixed origin, e.g. `http://frontend:3000`; no path, credentials, query or fragment |
| `REVALIDATION_SECRET` | Same server-only random secret for sender and receiver, at least 32 non-placeholder characters; never NEXT_PUBLIC-prefixed |
| Database/Redis/app secrets | Private generated values from `.env.example`; tests generate their own |

For a **new empty** development environment, configure `.env`, then run
`docker compose up --build -d`. Install host frontend tools with
`corepack pnpm install --frozen-lockfile` from `frontend/`. Open localhost:3000;
API docs are localhost:5000/docs when enabled. Direct development ports are not a
protected production deployment.

For this existing populated database, first schedule the reviewed rollout in the
[Phase 5 handoff](phase-5-handoff.md) and [Phase 6 handoff](phase-6-handoff.md):
take and verify a restorable backup, stop old API/worker/beat readers and writers,
build compatible images, then apply c510001 after c410001 and c650001 after
c510001 with `docker compose run --rm --no-deps api flask --app wsgi db upgrade`.
Run only while PostgreSQL/Redis are healthy and the maintenance window is active.
c510001 rewrites/indexes populated search storage; c650001 drops legacy image
metadata. Its downgrade restores schema, not deleted values. Reconcile story
leads using the bounded existing CLI if required by the Phase 6 procedure. Verify
news/search/worker behavior before reopening traffic. This task has not performed
that live rollout. Avoid running the default startup migration unintentionally
against the existing database.

## Reproduce acceptance safely

Run heavy suites sequentially. Close only owned test processes; preserve all
development volumes. The runners do not automatically pause development services.
If memory is insufficient, arrange a maintenance pause and record what to restart.

1. Build dependency images: `docker build --target dev -t naijanews-backend:dev backend`,
   then `docker build -t naijanews-frontend:latest frontend`.
2. From `frontend/`, frozen-install dependencies, then
   `corepack pnpm exec playwright install chromium` (Linux hosted runners also
   use `--with-deps`). Use the pinned package manager; do not disable TLS checks.
3. Run frontend lint/typecheck/format:check/test/build/audit and contract checks;
   run backend Ruff/mypy/import checks/audits and the full isolated backend runner.
   Windows full suite: `./infra/scripts/test-backend.ps1`; Bash equivalent:
   `bash ./infra/scripts/test-backend.sh --require-integration`.
   For new per-case Phase 4–6 ledgers and quality/dispatch evidence, Windows:
   `./infra/scripts/test-backend.ps1 -PytestArgs @('--require-integration', '--phase3-evidence-dir=test-results/phase710', '--junitxml=test-results/phase710/full.xml', '-o', 'junit_family=xunit1')`;
   Bash: `bash ./infra/scripts/test-backend.sh --require-integration --phase3-evidence-dir=test-results/phase710 --junitxml=test-results/phase710/full.xml -o junit_family=xunit1`.
4. Windows: `./infra/scripts/accept-public-frontend.ps1`. Bash:
   `bash ./infra/scripts/accept-public-frontend.sh`. `make e2e` wraps the latter;
   `make ci` adds this gate after existing mandatory checks. Expected failures
   still return nonzero. `--skip-build` is permitted only with a matching image
   source label; PowerShell wrapper exposes `-SkipBuild`.
5. Inspect `docs/evidence/phase7/stage7.10/` and ignored
   `backend/test-results/naijanews-refresh-<id>/`: commands, dataset, browser JSON,
   screenshots/traces, all twelve Lighthouse JSON/HTML reports and cleanup.

Never combine `docker-compose.test.yml`, `docker-compose.refresh.yml` or benchmark
Compose with development Compose. Integration fixtures truncate tables. The
acceptance lab has only one ephemeral loopback nginx port, private app/data
services, generated secrets and disposable tmpfs. The fixture app rejects other
targets and nonempty initial seeds. Full Phase 3–6 mandatory integration cases
remain required; browser tests do not replace them.

Normal cleanup is automatic and covers all profiles. On interruption, use
`python infra/scripts/verify-refresh-stack.py --cleanup-project naijanews-refresh-<12hex>`
with the exact project printed by that run. It validates the project before
all-profile down and checks remaining containers/networks. Do not use global
Docker prune or delete development volumes. Preserve failure reports before
removing owned artifacts. Restore only services deliberately paused, using
`docker compose up -d --no-deps api worker beat frontend` when their current
schema/image compatibility has been reviewed.

## Refresh activation, disable and recovery

Production infrastructure/TLS is not supplied by this test ingress. In the actual
environment, expose only nginx; frontend/API/worker/data must have no public-port
bypass. Deny normalized `/internal` and `/internal/*` publicly, including encoded
and ambiguous separator variants. Preserve exact API CORS, body limits and the
existing socket-IP limiter. Run the denial matrix and private authentication
checks against that deployed topology before enabling producers.

The receiver accepts only POST JSON up to 32 KiB with bounded tag lists and an
entirely validated batch. HMAC-SHA256 signs the exact ASCII timestamp, `.`, and raw
UTF-8 body bytes. Headers are X-Revalidation-Timestamp and
X-Revalidation-Signature (`sha256=<64 lowercase hex>`); clock window is ±60s.
Unsigned/wrong/tampered/old/future/oversize/malformed requests invalidate nothing.
Keep clocks synchronized. Successful 204 immediately expires verified tags with
`{expire: 0}`; duplicate valid delivery may safely repeat expiration.

Activation sequence: deploy compatible receiver/proxy with producers disabled;
install matching private secrets; prove external denial and no bypass, private
bad-signature rejection and valid-signature 204; enable intended sender services
and singleton beat; perform a normal approved-feed commit; measure server freshness
within 15 seconds and visible banner within 60 seconds. Record the environment,
revision and actual timing. A local lab pass is insufficient authorization to
declare production enabled. D18 seed activation remains the owner's separate gate.

To disable, set REVALIDATION_ENABLED=false and recreate sender API/worker/beat
processes so their configuration reloads; stopping only beat does not disable
queued delivery. Keep receiver denial/authentication intact. Review pending Redis
intent and retry state without deleting shared keys. To repair a mismatch,
disable producers, align private secrets and origin, repeat auth/denial checks,
then re-enable and observe pending-work recovery. Never log signed bodies/secrets,
force-expire production caches to disguise timing, or weaken authentication.

Application rollback: disable delivery, stop incompatible writers, roll back to
images compatible with the current database or restore the verified backup in a
maintenance window. Reversing c650001 cannot recover old image values. Re-test
API/search/news, internal denial and refresh before reopening traffic. Do not
make destructive database recovery an automatic step of frontend rollback.

## Diagnosis and remaining human actions

| Symptom | Check / response |
|---|---|
| Blank or unavailable feed | Inspect frontend/API logs and ready probe, then real articles/categories/search responses; check c510001/c650001 rollout and API_INTERNAL_URL, not only health |
| Browser pagination/autocomplete fails | Verify public origin/CORS, exact supported query keys, signed cursor lifetime and Retry-After; wait then explicitly retry/restart |
| Banner absent | Home/category/tag only, visible tab, original baseline; inspect pending intents, singleton beat, workers, private receiver statuses and matching secret/clock |
| Stale news | Check original API cache deadline, sender scope/tag mapping and actual receiver 204; run normal commit proof without manual invalidation |
| Missing page blank without scripts | Known Next dynamic404 finding; retain true 404 and report it until a supported visible SSR fix passes regression |
| Lab exits nonzero | Read the exact failed required case and raw report; zero skips does not mean zero failures |

Before formal acceptance a human must:

1. Review populated screenshots and real 200% browser zoom, narrow topic-bar
   scrolling, long Unicode text, all densities, keyboard and screen-reader behavior
   (NVDA/VoiceOver or equivalent); record device/browser/AT versions and outcomes.
   Automated axe and CSS-zoom checks do not provide manual WCAG sign-off.
2. Resolve the dynamic no-JavaScript 404 finding, current failed browser/Lighthouse
   gates where reported, the remaining dependency advisory, and inherited Phase 4/5
   API p95/resource failures. Re-run relevant gates and preserve earlier evidence.
3. Approve and perform the populated c510001/c650001 rollout/backup procedure and
   verify real data. Activate refresh only after the actual ingress/auth checks.
4. Configure the intended GitHub repository/remote. When authorized, push the
   feature branch and open a PR; never push directly to main. Configure Actions
   permissions, artifact retention and branch protection with the backend matrix,
   integration, frontend, secrets and public_acceptance checks. No deployment or
   AWS credentials are required for this disposable acceptance lab.
5. Obtain the first green hosted run, review artifacts and remaining manual
   findings, then explicitly approve phase acceptance. A workflow file, local
   passing subset or this handoff does not substitute for that approval.
