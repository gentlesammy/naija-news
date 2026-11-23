# NaijaNews

The [Phase 9 deployment plan](milestone9_plan.md) breaks AWS deployment and
production hardening into proposed stages 9.0–9.11, with dependencies,
acceptance checks and an operator handoff.

[Stages 8a.12–8a.13](docs/phase-8a-verification.md) add mandatory admin route,
CSRF, audit, and production browser acceptance. The
[operator handoff](docs/phase-8a-handoff.md) covers rollout through migration
`c880001`, two-owner bootstrap, recovery, and incident response. The
[ASVS review](docs/security/phase-8a-asvs.md) tracks open security findings.
Independent review, deployment verification, hosted CI, and owner acceptance
remain pending.

[Stage 8a.11](docs/phase-8a-stage-8a.11.md) adds the standalone admin HTTPS
acceptance lab. Its Windows and Bash runners create a disposable Compose
project, exercise real Chromium cookies and independent Flask processes,
and retain a sanitized evidence report.

[Stages 8a.9–8a.10](docs/phase-8a-stages-8a.9-8a.10.md) add the Next.js admin
interface for sign-in, enrolment, recovery, account settings, sessions, and
owner account and invitation management. The browser uses the existing Flask
admin API on the same HTTPS origin. The report includes commands for the
production browser suite with synthetic users. Isolated HTTPS ingress
verification follows in Stage 8a.11.

[Stage 8a.8](docs/phase-8a-stage-8a.8.md) adds security email delivery and offline
country-change detection for admin sign-ins. The worker recovers committed
outbox items after a lost enqueue. Development may opt into redacted console
summaries. Production SES uses the EC2 instance role and a distinct keyring for
private invitation delivery. Migration **c880001 follows c860001**. The report
documents dataset provenance, settings, verification and the remaining live
SES, ingress and browser gates.

[Stages 8a.6–8a.7](docs/phase-8a-stages-8a.6-8a.7.md) add audited CLI bootstrap,
password/TOTP login, session-bound step-up, restricted enrolment/recovery and
owner-protected account/invitation management. Migration **c860001 after c810001**
keeps encrypted pending factors separate from confirmed credentials. See the
report for operator procedures, local verification and remaining gates, and
[ADR 0022](docs/adr/0022-admin-authentication-and-account-lifecycle.md) for failure
and last-owner contracts. Development is not migrated or activated; notification
dispatch, UI, HTTPS acceptance and formal security/hosted/owner approval remain
subsequent work. Earlier checkpoints below retain their historical scope/results.

[Stages 8a.4–8a.5](docs/phase-8a-stages-8a.4-8a.5.md) add durable/Redis session
authority, audited revocation, default-deny permissions, same-origin CSRF and
distributed abuse controls. The new CSRF bootstrap uses a separate admin OpenAPI
contract and generated client; login/account journeys remain Stages 8a.6–8a.7.
ADMIN_ORIGIN defaults empty and fails admin requests closed; runtime admin docs
remain disabled. No development migration or authentication activation is performed.
Final local verification passes 1,245 backend tests, 104 final focused tests and 351
frontend tests plus the production build; see the report for retained failures,
inherited findings and pending security/hosted/owner gates.

The [Milestone 8a plan](milestone8a_plan.md) breaks the admin security foundation
into Stages 8a.0–8a.13, with dependencies, acceptance cases and eight implementation
batches. It covers identity, sessions, permissions, audit, notifications and the
account-management UI; operational admin workflows remain Phase 8b.
[Stage 8a.0](docs/phase-8a-stage-8a.0.md) now delivers the baseline,
[security contracts](docs/adr/0020-admin-security-contracts.md) and threat model;
[Stages 8a.1–8a.3](docs/phase-8a-stages-8a.1-8a.3.md) add account storage,
credential primitives and transactional audit/notification intents. Migration
**c810001 follows c650001**; development rollout and restricted database-role
provisioning are separate operator steps. Admin HTTP authentication and session
flows start in later stages. The mandatory local backend run passes 1,143 tests;
the current report retains image-tool audit findings and rollout limits. GitHub
remote setup and hosted CI remain pending; existing workflow files do not establish
hosted verification.

**Stages 7.10–7.11:** [Verification](docs/phase-7-verification.md) and the
[consumer/operator handoff](docs/phase-7-handoff.md) add pinned production browser,
axe and mobile Lighthouse acceptance on the isolated ingress stack. Windows:
`./infra/scripts/accept-public-frontend.ps1`; Bash: `make e2e`. Required failures
return nonzero; exact case inventories reject skips and expected failures.
See the verification ledger for actual outcomes and remaining manual, inherited
performance/security, hosted-CI and owner gates. Development delivery remains off;
no live migration, deployment or push is performed.

Phase 7 local results: 1,121 backend tests, 347 frontend tests and seven axe scans
pass. Browser acceptance passes 34 cases and retains five failing dynamic 404
views without JavaScript. Mobile Performance scores 68–80 miss the >=90 target;
Accessibility 96 and CLS 0 pass. Phase acceptance remains pending.

**Earlier frontend checkpoint:** [Stage 7.9](docs/phase-7-stage-7.9.md) adds a
standalone protected ingress and real ingestion/Celery/signed-refresh/browser proof.
All 11 cases pass, including 64 public internal-path denials, conservative server
freshness of 11.217 seconds and visible banner timing of 34.091 seconds. The current
frontend suite passes 347 tests. Run make test-refresh, or
./infra/scripts/verify-refresh-stack.ps1 on Windows; it owns disposable data,
authentication-gated delivery and all-profile cleanup. Development delivery stays
disabled and its database is unchanged. Next is 7.10 full acceptance; inherited
404/audit/performance, hosted-CI and owner gates remain open.

Stages 4.10–4.11 add mandatory Phase 4 acceptance cases, live OpenAPI validation, an isolated 100k-article HTTP benchmark and the consumer handoff. See [current verification](docs/phase-4-verification.md), [handoff](docs/phase-4-handoff.md) and [ADR 0009](docs/adr/0009-public-api-acceptance-and-isolated-benchmarks.md). Apply new index migration **c410001** after existing **c430001**. Hosted CI is deferred by the owner; Phase 4 sign-off remains pending.

A Nigerian news aggregator: headlines from approved publishers, grouped by category and story, always linking back to the source. Design: [architecture.md](architecture.md). Conventions: [AGENTS.md](AGENTS.md).

The [Milestone 7 plan](milestone7_plan.md) breaks the public frontend MVP into
Stages 7.0-7.11 with dependencies, implementation batches and local acceptance gates.
Stage 7.0 delivers the [baseline](docs/phase-7-stage-7.0.md) and
[integration decisions](docs/adr/0012-public-frontend-integration.md); later stages,
GitHub remote setup and hosted CI execution remain pending.
[Stages 7.1-7.2](docs/phase-7-stages-7.1-7.2.md) add the generated-type public API
client and shared accessible shell/headline/story components.
[Stages 7.3-7.4](docs/phase-7-stages-7.3-7.4.md) add server-rendered home, category,
tag, story coverage and publisher pages, ordinary cursor links and trusted-origin
metadata. Search, interactive pagination and live refresh follow in later stages.
Browser visual review and a known Next.js dynamic 404 view failure without
JavaScript remain acceptance follow-ups.

[Stage 7.4a](docs/phase-7-stage-7.4a.md) implements the modern green/ivory UI,
original NN identity, featured coverage cards and responsive headline layouts.
[Populated design previews](docs/evidence/phase7/stage7.4a/preview/index.html) are
available offline; browser visual/zoom acceptance remains pending.
[Stage 7.4b](docs/phase-7-stage-7.4b.md) adds the ID-resolved `/out/[id]` branded
publisher handoff: two visible seconds, immediate Continue, cancellation and safe
Back behavior. Headline links open it in a new tab; the publisher opens in that tab.
Advertising remains inactive. [Handoff preview](docs/evidence/phase7/stage7.4b/preview/handoff.html)
and [ADR 0013](docs/adr/0013-modern-ui-and-branded-publisher-handoff.md) describe the
journey. Browser transition review and five no-JavaScript dynamic 404 views remain
acceptance gaps.

[Stage 7.4c](docs/phase-7-stage-7.4c.md) applies the owner news-wire direction:
compact rows, local Plus Jakarta Sans, real topic/source links and working
Compact/Cosy/Comfortable spacing controls. Category icons and the handoff behavior
are preserved. [Updated populated previews](docs/evidence/phase7/stage7.4c/preview/index.html)
include all densities and the flat handoff. Implementation and 194 passing tests
are local; browser visual/zoom acceptance and inherited failures remain open.
[Stage 7.5](docs/phase-7-stage-7.5.md) adds **[search](http://localhost:3000/search)**:
a native GET form, server-rendered results, query/category/publisher filters,
ordinary cursor navigation and accessible publisher autocomplete with debounce,
cancellation and Retry-After recovery. [Search previews](docs/evidence/phase7/stage7.5/preview/search.html)
use fixtures; live data/migration prerequisites remain in the existing handoffs.
244 frontend tests/build pass locally; browser and inherited gates remain open.
[Stage 7.6](docs/phase-7-stage-7.6.md) adds explicit Load more to article, story,
search and coverage lists. It preserves native next-page links, API order and
focus, with scoped cursor recovery and five-page retention bounds. Home/topic
feeds use separate article/story cursors. [Pagination previews](docs/evidence/phase7/stage7.6/preview/pagination.html)
are fixture-only; browser and inherited acceptance gates remain open. The default
frontend test runner uses one worker; 267 tests and production build pass locally.
The current acceptance and operational state is linked above; these earlier
checkpoints retain their historical results.

The [Milestone 6 plan](milestone6_plan.md) replaces publisher images with two-letter
category icons, following [ADR 0011](docs/adr/0011-category-icons-replace-publisher-images.md).
Stages 6.0–6.7 implement backend image retirement, a reusable accessible icon component
and legacy schema cleanup. See [verification](docs/phase-6-verification.md) and the
[consumer/operator handoff](docs/phase-6-handoff.md). Migration **c650001 follows
c510001**; stop old readers/writers and back up before applying it. The v1 image field
remains null. Hosted CI, browser visual review and owner acceptance remain pending.
No media storage or MinIO service is needed.

The [Search implementation plan](milestone5_plan.md) breaks Phase 5 into dependent
stages and implementation batches. [Stage 5.0](docs/phase-5-stage-5.0.md) delivers
the baseline and [search contracts](docs/adr/0010-search-contracts.md).
[Stage 5.1](docs/phase-5-stage-5.1.md) adds generated PostgreSQL search storage:
apply migration **c510001 after c410001** before updated ORM writers. Populated
databases need a backup and maintenance window for the table rewrite/index builds.
[Stage 5.2](docs/phase-5-stage-5.2.md) adds search query schemas, Unicode input
normalization and dedicated query errors. [Stage 5.3](docs/phase-5-stage-5.3.md)
adds bounded PostgreSQL matching/ranking services and public projections in owning
read-only transactions. [Stage 5.4](docs/phase-5-stage-5.4.md) adds signed ranked
cursor traversal with bounded snapshots and current eligibility checks.
[Stage 5.5](docs/phase-5-stage-5.5.md) exposes `GET /api/v1/search` with the shared
120/minute and dedicated 30/minute Redis quotas, exact public CORS and generated
contracts. [Stage 5.6](docs/phase-5-stage-5.6.md) adds publisher autocomplete through
`GET /api/v1/publishers?q=Punch`: exact/prefix matching with bounded fuzzy fallback,
stable ranked cursors and the same dedicated search quota.
[Stage 5.7](docs/phase-5-stage-5.7.md) adds bounded query caching and weak validators.
Search freshness ends at its next five-second rank epoch; publisher query freshness
ends within 60 seconds and the original snapshot deadline. Publisher discovery
without `q` keeps its existing policy.
[Stage 5.8](docs/phase-5-stage-5.8.md) makes Phase 5 integration cases mandatory,
records parameter-aware Phase 5 acceptance evidence, and retains the existing Phase
3/4 gates. Local correctness is separate from hosted CI, which remains deferred.
[Stage 5.9](docs/phase-5-verification.md) adds the isolated 100k search/autocomplete
benchmark and measured query-plan tuning. Its latency targets currently fail;
performance acceptance and phase sign-off remain pending. Use `-Suite phase5` for
search or `-Suite all` to include the existing Phase 4 regression scenarios.
[Stage 5.10](docs/phase-5-handoff.md) delivers the web/mobile consumer contract,
migration/backup/rollback procedures, bounded diagnostics and acceptance ledger.
The recorded local correctness result is 1,111 passing backend tests; search
performance acceptance failed. Phase 4 obligations, hosted CI and owner sign-off
remain pending. The handoff lists the remaining GitHub and owner actions.

**Status:** Phases 0–2 are complete. Phase 3 implementation through Stages 3.0–3.10 is ready for review: classified seven-stage ingestion, additive duplicate updates, atomic story maintenance, cache/refresh hooks, mandatory integration CI, and real cross-process delivery verification. See [the Phase 3 handoff](docs/phase-3-handoff.md). Hosted CI and owner phase sign-off remain pending because this checkout has no Git remote. Stage 4.1 public schema/cursor foundations are implemented at the owner's request; Stages 4.0-4.11 are implemented locally, with final acceptance pending, including ranked coverage, accurate polling, response caching, and HTTP validators. Earlier Stage 4.2 verification passed 560 backend tests (194 integration); the current batch evidence is linked above. Hosted CI is deferred by the owner. See [Stage 4.0 evidence](docs/phase-4-stage-4.0.md). See [Stage 4.1 evidence](docs/phase-4-stage-4.1.md) and [ADR 0003](docs/adr/0003-public-contract-foundations.md). Refresh delivery stays disabled until the Phase 7 receiver exists. D18 seed drafts remain inactive. The public frontend now includes the Stage 7.3-7.4 news pages; later frontend stages and acceptance remain pending.

Historical Stage 4.1 verification: **539 backend tests pass, including 173 integration tests**, in a byte-verified temporary source/fixture copy. Strict mypy passes on 72 files and all six import contracts pass. [Current evidence](docs/phase-4-stage-4.1.md) records the initial workspace worker timeout, fixture portability issue, and remaining hosted acceptance. The [Phase 3 handoff](docs/phase-3-handoff.md) preserves the earlier checkpoint.

Stage 3.1 adds migration `c31a001`; apply it before using the updated models on an existing database. It stops on conflicting normalized aliases/mappings for explicit resolution. Dictionary expansion and acronym/ambiguity annotations remain review drafts; normal seeding preserves the current 81 tags and existing editorial edits.

## Run with Docker (recommended)

```bash
cp .env.example .env        # then replace every "change-me" value
docker compose up --build
```

| URL | What |
|---|---|
| http://localhost:5000/api/v1/health | Liveness |
| http://localhost:5000/api/v1/articles | Public articles with cursor paging |
| http://localhost:5000/api/v1/search?q=Tinubu | Ranked article search with category/publisher filters |
| http://localhost:5000/api/v1/categories | Category discovery |
| http://localhost:5000/api/v1/tags | Active tag discovery |
| http://localhost:5000/api/v1/publishers | Active publisher discovery |
| http://localhost:5000/api/v1/stories | Ranked stories with current public coverage |
| http://localhost:5000/api/v1/updates?since=initial | Start a global new-headline polling baseline |
| http://localhost:3000 | Public news: top stories and latest headlines |
| http://localhost:3000/categories/politics | Category news |
| http://localhost:3000/tags/oyo | Tag news (when active) |
| http://localhost:3000/stories/1 | Story coverage (use an existing public story ID) |
| http://localhost:3000/publishers/punch | Publisher headlines |
| http://localhost:5000/api/v1/health/ready | Readiness (PostgreSQL + Redis) |
| http://localhost:5000/docs | Swagger UI |
| http://localhost:5000/api/v1/openapi.json | OpenAPI 3 document |

Postgres and Redis are published on `127.0.0.1` only (ports 5432 and 6380). `migrate` runs `flask db upgrade` once, and `api`, `worker`, and `beat` start after it succeeds. Backend services share one dev image; the frontend image installs only packages needed to run Next.js.

If the frontend reports **Unavailable** after backend updates, check backend
startup logs and recreate containers from the updated image after migrations.
An observed stale-image/migration outage and the complete human recovery and
phase-closure steps are documented in the
[Phases 0–4 operator checklist](docs/phase-0-4-operator-checklist.md).

Story lists accept category/tag filters and freeze ranking order/scores for a
60-second traversal while checking current visibility, leads, and outlet counts.
Story detail accepts limit/cursor to access all coverage through bounded pages.
Use an article page's meta.updates_version, or data.version from the initial poll,
as the next updates since value. Counts include currently public first arrivals;
metadata edits and re-enabling previously public rows add none. Polling tokens
expire after 24 hours; HTTP 400 invalid_update_version requires an explicit restart
with since=initial. Polling is never cached. Phase 4 news responses supply weak ETags. Send
If-None-Match to receive a bodyless 304 when unchanged, preserving the previous
body. Age and Expires retain the original materialization deadline; normal data
has at most sixty seconds of freshness, and stories are capped at their next
five-second epoch. Response-cache failures use no-store database responses where the
endpoint permits fallback. Health and API problems are also no-store.

All news endpoints share 120 requests per minute per socket IP, including HEAD,
invalid requests, cached reads, and 304s. A 429 problem has code `rate_limited` and
numeric Retry-After. Limiter Redis failure returns 503/Retry-After 5; probes, docs,
and OPTIONS remain exempt. Forwarded IP headers are ignored in the current stack.
CORS allows exact configured origins only on public news and health reads; admin
paths receive no CORS. Search and publisher query mode share a dedicated 30/minute Redis budget;
invalid queries, HEAD and conditional requests count against both policies.
Both query endpoints support ETag/If-None-Match and bodyless HEAD/304. Age and
Expires retain the original representation deadline; hits never renew it. Ranked
cursors expire after 60 seconds; a 400 `invalid_cursor` requires
restarting without the cursor. See [Stage 4.9](docs/phase-4-stage-4.9.md) and
[Stage 5.5 requests/errors](docs/phase-5-stage-5.5.md).

Query responses use a separate bounded Redis store: at most 128 entries, 1 MiB
per encoded representation and 16 MiB of encoded payloads in total (Redis allocator
overhead is additional). Admission refusal or response-store failure uses a fresh
`no-store` read while snapshot/version dependencies remain available. Limiter
outages still fail closed. See [Stage 5.7 verification](docs/phase-5-stage-5.7.md).

Publisher `q` accepts 2–200 characters after NFC normalization and trimming.
An empty query is a 400 `invalid_publisher_query`; omit `q` for normal discovery.
Active literal prefixes take priority over all fuzzy candidates. If no prefix
exists and the folded query has at least three characters, PostgreSQL compares
full normalized names with similarity strictly above 0.30. Percent, underscore
and backslash are literal in prefix queries. The selected mode and IDs stay frozen
for the original 60-second traversal; materialization rechecks current activation
and matching. Cache hits retain bounded freshness rather than requerying every row.
See [Stage 5.6 behavior and verification](docs/phase-5-stage-5.6.md).

## Disk space

The frontend Docker image uses a production-only dependency stage, and backend Compose services share one image tag. The development databases remain in named volumes; do not remove them to reclaim build space. The generated `frontend/node_modules`, `frontend/.next`, and pnpm cache can be cleared after checks and restored with `pnpm --dir frontend install --frozen-lockfile`. Host free space may lag behind image or cache deletion while Docker releases blocks.

## Run the backend on the host

Requires Python 3.12+ and PostgreSQL and Redis reachable at the URLs in `.env` (e.g. `docker compose up postgres redis`).

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
pip install --no-deps -e .                          # install the backend package for both pytest entry points
flask --app wsgi run --debug
```

## Tests

```bash
cd backend
pytest                          # unit + API tests, no services needed
docker compose run --rm api pytest   # same suite inside the container
```

Integration tests (marked `integration`) run against real services when `TEST_DATABASE_URL` and `TEST_REDIS_URL` are set. Otherwise they are skipped.

On Windows, prefer the isolated runner from the repository root (requires the existing `naijanews-backend:dev` image; build it with `docker compose build api`):

```powershell
./infra/scripts/test-backend.ps1
./infra/scripts/test-backend.ps1 -PytestArgs @('-m', 'integration')
```

It creates a unique test-only Compose project, PostgreSQL/Redis in memory-backed storage, and temporary credentials, applies migrations, runs pytest, and removes its test containers afterward. It publishes no ports and mounts no development data volumes. Do not combine `docker-compose.test.yml` with the development Compose file. Manual integration targets must be disposable: fixtures truncate tables and reset identities.

Full runs enforce Phase 3, Phase 4 and Phase 5 acceptance without skipped gates. Linux/macOS use
`bash ./infra/scripts/test-backend.sh` or `make test-integration` (Docker Compose
and OpenSSL required). `make ci` now includes this isolated integration target.
Explicit targeted runs may omit strict coverage; see the handoff for artifact flags.

## Milestone 1 verification

Install the backend package after its dependencies (the editable build uses pinned
setuptools, a build-time dependency only). From `backend/`, both `pytest` and
`python -m pytest` must work. No PYTHONPATH or sys.path changes are needed.
Run `python export_openapi.py` from that directory after health schema changes.
The public frontend types are generated with `pnpm --dir frontend types`; the admin contract is planned.

Health successes use `data` and `meta` envelopes; failed readiness uses 503
problem+json with a `service_unavailable` code and dependency checks. See
architecture.md section 10 for the exact contract.

Beat's Docker healthcheck measures scheduler-loop progress with a monotonic
heartbeat, including while idle. It does not prove that a worker successfully
executed a periodic task. See architecture.md section 14 for timing and limits.

## Phase 4 acceptance and performance

Read the [verification report](docs/phase-4-verification.md) and
[public API handoff](docs/phase-4-handoff.md) for endpoint filters/fields, cursor
expiry, exact polling semantics, cache/rate failures and Phase 7 integration.
Apply `flask --app wsgi db upgrade` before updated workers/API; c410001 adds
reverse category/tag indexes after c430001. Index creation needs a maintenance
window on populated databases.

```powershell
# Existing dev image; standalone disposable PostgreSQL/Redis.
./infra/scripts/test-backend.ps1
./infra/scripts/check-contracts.ps1
# Run independently after tests/builds finish; never merge Compose files.
./infra/scripts/benchmark-backend.ps1 -Samples 300 -Warmup 20 -Concurrency @(1, 4) -PauseDevelopment
```

Linux/macOS equivalents are the matching `.sh` scripts. `make ci` includes
contract regeneration comparison; `make benchmark-backend` is the explicit
performance step. Benchmark artifacts include raw latency samples, real query
plans, fixture counts and resource metadata under ignored `backend/test-results/`.
`-PauseDevelopment` (Bash: `--pause-development`) temporarily pauses running
development services and restores them afterward; one-off check/export jobs are
excluded. Run benchmarks after other checks and builds have finished.
The lab refuses nonempty or incorrectly identified databases and uses no
development data volumes. Timing failures exit nonzero and retain artifacts.
The manual performance workflow can publish the same evidence after a remote
is configured. Hosted CI and owner Phase 4 sign-off are still pending.
