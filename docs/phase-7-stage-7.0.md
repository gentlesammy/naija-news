# Stage 7.0 - Public frontend baseline and integration decisions

Date: 2026-11-14. Status: baseline and decisions delivered locally; runtime stages
7.1-7.11 remain pending. [ADR 0012](adr/0012-public-frontend-integration.md) is the
normative route, transport, cache and network decision for subsequent implementation.
See [plan](../milestone7_plan.md), [README](../README.md), [AGENTS](../AGENTS.md)
and [architecture](../architecture.md).

## Authorization and revision

The owner explicitly requested Stage 7.0. This permits its baseline and design
work while prior phase gates remain open; it grants no earlier phase sign-off.
Base commit: `586c11c9d2c3d594abf4ba527f8823067793db7d` on
`feat/phase-4-prerequisites`. At entry, README.md was modified and milestone7_plan.md
was untracked from the preceding authorized planning task; those changes are
preserved and extended. `git remote -v` returned no entries. Workflow definitions
exist, but no hosted run, branch protection or GitHub repository setup is claimed.
No commit or push is part of this stage.

## Observed runtime and rollout baseline

| Item | Observation on this checkout / running stack |
|---|---|
| Host | Windows/PowerShell; Node v24.19.0; Python 3.14.7 |
| Package tooling | Host pnpm 12.18.0; project declares pnpm@9.12.2; use the declared version for reproducible later installs |
| Installed frontend | Next 16.4.3, React 19.3.0, TypeScript 5.9.3, Tailwind 4.3.3, Vitest 4.1.12 |
| Docker runtimes | API Python 3.12.16; frontend Node v22.23.4 |
| Database | Read-only `flask --app wsgi db current` in running API reports c410001; PostgreSQL version table independently reports c410001 |
| Checkout migration head | c650001 after c510001 after c410001; c650001 retires image metadata |
| Running services | API, worker, beat, PostgreSQL and Redis healthy; frontend running without healthcheck |
| Frontend container | `next dev`, not a production acceptance build; production-only dependency install in its Dockerfile omits dev test tools |
| Docker memory | 8,267,546,624 bytes available to Docker (~7.70 GiB); not a measurement of current free memory |

The running database is behind checkout models and search/image-retirement
migrations. Health is not proof of rollout compatibility. Before later live news
validation, rebuild compatible images, stop old writers/readers, back up populated
data and apply reviewed migration ordering. c510001 may rewrite/index populated
tables; c650001 downgrade restores schema, not deleted image values. See the
[Phase 5 handoff](phase-5-handoff.md) and [Phase 6 handoff](phase-6-handoff.md).
No migration, restart, data truncation, image build, secret change or refresh
activation was performed in Stage 7.0. Do not run destructive integration fixtures
against this development database. No secrets or full container environment were
printed during inspection.

## Contract inventory

Generated source: `frontend/src/lib/api/schema.d.ts`; authoritative public contract:
`docs/openapi/v1.json`. Generated `paths` exposes per-method query/path types and
`components["schemas"]` exposes envelope/data types. Operations have no operationId;
do not assume an SDK with named methods already exists. Current client exports
only getHealth, imports server-only, and reads API_INTERNAL_URL with localhost fallback.
There is one app page (health shell), not an existing public news route suite.

| GET resource (under /api/v1) | Accepted query keys | Generated 200 schema |
|---|---|---|
| `/articles` | limit, cursor, category, tag, publisher, since | ArticleList |
| `/articles/{id}` | None | ArticleDetail |
| `/stories` | limit, cursor, category, tag | StoryList |
| `/stories/{id}` | limit, cursor | StoryDetail |
| `/categories` | limit, cursor | CategoryList |
| `/tags` | limit, cursor, kind, q | TagList |
| `/tags/{slug}` | None | TagDetail |
| `/publishers` | limit, cursor, optional q | PublisherList |
| `/publishers/{slug}` | None | PublisherDetail |
| `/search` | required q, limit, cursor, category, publisher | SearchList |
| `/updates` | required since | Updates |
| `/health`, `/health/ready` | None | Liveness, Readiness |

List default limit is 20, maximum 100. Unknown/repeated query keys are rejected.
Article metadata includes updates_version plus next_cursor/has_more; search metadata
does not include an updates baseline. Updates returns data.version and new_count,
with empty meta. Only `since` is accepted: no scoped banner counts exist. Discovery
kind is person/place/organisation/topic. Search/publisher query text uses ADR 0010
normalization and 2-200 code points. Tags q instead accepts 1-100 characters.
Stories expose lead_article, publisher_count, score, last_updated_at, up to three
other_outlets; detail adds bounded articles. Other outlets are a preview, not all
coverage; use publisher_count and coverage cursors rather than counting the preview.

Articles include ordered categories and image:null. Use Phase 6 helpers with the
first article category (story lead category for stories), NFC/uppercase/grapheme
rules, NN fallback, reserved dimensions and safe text; never request publisher
images. Article links open the publisher with noopener/noreferrer attribution.
API ID precision beyond JS safe integers is an explicit limitation in ADR 0012.
Cursor expiry/recovery must be handled independently from HTTP cache expiry; a
fresh page response cannot extend its original traversal lifetime.

## Decisions delivered

ADR 0012 fixes all six routes, section sizes/order, bounded category lookup,
URL-backed search/continuation state, metadata/canonicals, no-JavaScript journeys,
404/error handling, generated client boundaries and safe-ID handling. Its cache
matrix covers every page and discovery/search dependency.

Important source findings:

- `core.cache.frontend_tags` maps global -> articles and omits categories/tags/
  publishers collection scopes and tag_dictionary. No stories tag is emitted.
  Discovery/detail reads therefore remain no-store; content caches carry articles
  plus relevant emitted resource scopes. Search and continuations are also no-store.
- API socket-peer quotas aggregate SSR traffic and, under nginx, proxied browser
  traffic. Existing 120/minute and shared 30/minute search limits remain unchanged.
  No forwarded-header trust or limiter exemption is added. Cold-concurrency capacity
  is measured and reported, not assumed sufficient for a public launch.
- Tagged cache envelopes require an independent age/deadline guard. Inspecting the
  local Next.js declarations/implementation confirms revalidateTag supports an expire
  profile and updateTag is Server Action-only. Immediate route-handler invalidation
  selects `{expire: 0}`; stale-while-revalidate alone does not prove freshness.
- Installed framework code plus [official revalidateTag](https://nextjs.org/docs/app/api-reference/functions/revalidateTag)
  and [fetch documentation](https://nextjs.org/docs/app/api-reference/functions/fetch)
  were reviewed. Official pages describe newer v16.4.6 when accessed; installed
  v16.4.3 remains the implementation target, so actual production behavior needs tests.
- Architecture's older generic revalidate:60, 60-second polling and "304-friendly"
  polling prose is refined here: preserve original age across layers, poll global
  updates no-store every 45 seconds while visible, and never treat polling as a 304
  endpoint. Architecture is updated to point to the controlling decision.

## Isolated acceptance fixture and resource budget

Later runner: standalone proposed `docker-compose.frontend-test.yml`, unique project
per run. Never merge with development Compose. Separate disposable PostgreSQL16 and
Redis7, API, one worker, beat (for recovery cases), production-built Next and nginx.
Fixtures apply all migrations through c650001 and seed deterministic local data.
No development named volumes, public publisher calls, AWS or real credentials.
One nginx loopback port is the only published application entry; internal API/Next
have no host ports. Browser reaches API through nginx; sender reaches Next internally.
Development direct ports do not satisfy this isolation proof.

Seed 240 public articles across 12 categories, 24 active tags and 4 active publishers;
include a 45-member/4-publisher story, same-member filter counterexamples, equal-time
rows, Unicode names, absent categories, and empty valid filters. Add held/hidden/
inactive-publisher/feed rows with known expected exclusion. Contract and component
fixtures cover missing category and unsafe IDs. Specialized mocked discovery tests
exercise >1,000 categories, repeated cursors, expiry and lookup failure without
requiring a large live taxonomy. Fixture ingestion uses respx/local fixture adapters,
never live feed URLs. Record expected IDs independently of rendered output.

Proposed runtime memory caps (MiB): PostgreSQL512, Redis128, API512, worker384,
beat192, frontend768, nginx64; total2,560 MiB plus Docker overhead. Run a single
Chromium worker with a 1,024 MiB budget; no parallel browser projects. Build Next
separately with a proposed 2,048 MiB budget before starting the acceptance stack.
These are initial budgets to verify, not measured guarantees. Check actual available
memory/disk first and stop on insufficient capacity; preserve development services
and volumes. Any temporary pause must use an explicit restorable runner option.
Run backend suites, frontend build, browser E2E and Lighthouse sequentially. Always
clean up owned test containers/volumes using the unique verified project identity.

Use production `next build` + `next start`; the current development Docker command
cannot validate production caching or Lighthouse. Pin Playwright/axe/Lighthouse
versions when added, record browser/runtime/hardware, fixture count and exact
commands. Lighthouse: mobile preset, default simulated throttling, fixed fixture,
three cold runs per home/category/story/search page, report each run and median;
median Performance>=90 and Accessibility>=95, CLS<0.1 on every measured run.
Warm cache runs are supplementary and labelled. Record screenshots, axe output,
keyboard/zoom/manual screen-reader review separately; score is not WCAG sign-off.

For refresh timing record UTC timestamps plus coordinator monotonic elapsed time:
T0 successful database commit, T1 receiver acceptance, T2 first server-rendered
category response containing new ID, T3 visible-tab banner announcement. Prewarm
cache, insert via normal fixture pipeline and existing dispatcher, request category
every second after T0 (account for quota), fail if T2-T0>15s or T3-T0>60s under
healthy conditions. Keep browser open before T0 and retain its original baseline.
Capture request counts/429s and network timing; disabled delivery, rollback, bad
signature and recovery have separate expected outcomes. Independent monotonic
clocks from different processes must not be subtracted. This stage records no timing
pass because receiver/pages/isolated ingress do not exist yet.

## Acceptance map

All IDs below are **planned/pending**. Add parameter variants to a mandatory
registry in later implementation; missing/skipped/xfail required cases must fail
the final gate. Attach revision, command, dataset, outcomes and raw artifact paths.

| ID | Required proof | Implementation / final verification |
|---|---|---|
| P7-01 | Typed operations, allowed query keys, timeout/problem/304 handling, safe IDs and no secret leakage | 7.1 / 7.10 |
| P7-02 | Category letters, safe text/links, publisher/time, WAT, focus/contrast, fixed dimensions | 7.2 / 7.10 |
| P7-03 | Home/category/tag same filters, two sections, bounded lookup and real 404 versus outage | 7.3 / 7.10 |
| P7-04 | Story coverage >20, correct count, story-bound cursor; publisher detail/filter/absence | 7.4 / 7.10 |
| P7-05 | GET search without JS, normalization/language, cancellation, autocomplete keyboard and quota recovery | 7.5 / 7.10 |
| P7-06 | Cursor load more, deduplication, reset/expiry, retained-page bounds and focus | 7.6 / 7.10 |
| P7-07 | Tagged matrix, age/expiry guards, no-store errors/queries, no stale HTML after refill | 7.7 / 7.10 |
| P7-08 | Exact Python HMAC bytes; unsigned/tampered/expired/future/oversize/malformed requests invalidate nothing | 7.7 / 7.9 |
| P7-09 | Visible-only global banner, fixed baseline, retry/backoff/expiry, no focus movement | 7.8 / 7.10 |
| P7-10 | External internal-path denial and no direct-port bypass; valid private delivery works | 7.9 / 7.10 |
| P7-11 | Real commit->sender->receiver->server<=15s and visible banner<=60s; rollback/debounce/recovery | 7.9 / 7.10 |
| P7-12 | Responsive/zoom, no-JS journeys, axe zero violations, keyboard and manual assistive review | 7.10 |
| P7-13 | Mobile Lighthouse thresholds/CLS, raw repetitions, quota saturation/cold load and no publisher image requests | 7.10 |
| P7-14 | Full local checks, inherited mandatory gates, audit findings, clean isolated cleanup and handoff | 7.10-7.11 |
| P7-15 | Git remote/PR/required checks, first hosted green run and owner acceptance | Owner / 7.11 |

## Existing evidence and outstanding gates

[Phase 6 verification](phase-6-verification.md) records historical 1,120 passing
backend cases plus final five-case retirement follow-up, 20 frontend tests, lint/
types/build, and byte-identical contract regeneration. It is not a new Stage 7 run.
One existing moderate frontend minimatch advisory remains (audit exit1); earlier
base-image findings remain separate. [Phase 5](phase-5-verification.md) and
[Phase 4](phase-4-verification.md) performance acceptance failures stay open.
Phase 6 browser visual/zoom review failed to start due to Windows browser sandbox;
it is pending, not passed. D18 and live refresh activation remain deferred.

Stage 7.0 verification is documentation/contract consistency only: compare inventory
against committed OpenAPI, sender tag mapping, generated types, installed framework
API and read-only migration output; check local Markdown links/anchors and whitespace.
No runtime regression suite, Lighthouse, Playwright, live refresh or hosted CI was
rerun for this documentation-only stage. The accompanying baseline JSON records
source hashes for inspection, not a claim that future acceptance has passed.

## Stage 7.0 verification result

Passed documentation consistency checks: 145 existing local links/anchors across
six guidance/decision documents; all 11 baseline source hashes; seven list/query
inventories matched the actual OpenAPI query-key sets and 200 response schemas;
all 15 acceptance IDs matched the pending baseline ledger. `git diff --check`
passed. Source/contract snapshots are in `phase-7-stage-7.0-baseline.json` alongside
this report. These checks validate the baseline, not future runtime acceptance.
