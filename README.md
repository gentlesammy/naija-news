# NaijaNews

Stage 4.9 adds shared Redis public rate limits and public-only CORS. See [current evidence](docs/phase-4-stage-4.9.md) and [ADR 0008](docs/adr/0008-public-rate-limits-and-cors.md). Local verification: **726 tests pass (273 integration, no skips)**; strict mypy passes on 95 files and six import contracts pass. Rebuild the backend image for the pinned Flask-Limiter dependency. No new migration; existing **c430001** remains required.

A Nigerian news aggregator: headlines from approved publishers, grouped by category and story, always linking back to the source. Design: [architecture.md](architecture.md). Conventions: [AGENTS.md](AGENTS.md).

**Status:** Phases 0–2 are complete. Phase 3 implementation through Stages 3.0–3.10 is ready for review: classified seven-stage ingestion, additive duplicate updates, atomic story maintenance, cache/refresh hooks, mandatory integration CI, and real cross-process delivery verification. See [the Phase 3 handoff](docs/phase-3-handoff.md). Hosted CI and owner phase sign-off remain pending because this checkout has no Git remote. Stage 4.1 public schema/cursor foundations are implemented at the owner's request; Stages 4.0-4.9 are implemented locally, including ranked coverage, accurate polling, response caching, and HTTP validators. Earlier Stage 4.2 verification passed 560 backend tests (194 integration); the current batch evidence is linked above. Hosted CI is deferred by the owner. See [Stage 4.0 evidence](docs/phase-4-stage-4.0.md). See [Stage 4.1 evidence](docs/phase-4-stage-4.1.md) and [ADR 0003](docs/adr/0003-public-contract-foundations.md). Refresh delivery stays disabled until the Phase 7 receiver exists. D18 seed drafts remain inactive. The public frontend is still a health shell.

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
| http://localhost:5000/api/v1/categories | Category discovery |
| http://localhost:5000/api/v1/tags | Active tag discovery |
| http://localhost:5000/api/v1/publishers | Active publisher discovery |
| http://localhost:5000/api/v1/stories | Ranked stories with current public coverage |
| http://localhost:5000/api/v1/updates?since=initial | Start a global new-headline polling baseline |
| http://localhost:3000 | Frontend health placeholder |
| http://localhost:5000/api/v1/health/ready | Readiness (PostgreSQL + Redis) |
| http://localhost:5000/docs | Swagger UI |
| http://localhost:5000/api/v1/openapi.json | OpenAPI 3 document |

Postgres and Redis are published on `127.0.0.1` only (ports 5432 and 6380). `migrate` runs `flask db upgrade` once, and `api`, `worker`, and `beat` start after it succeeds. Backend services share one dev image; the frontend image installs only packages needed to run Next.js.

Story lists accept category/tag filters and freeze ranking order/scores for a
60-second traversal while checking current visibility, leads, and outlet counts.
Story detail accepts limit/cursor to access all coverage through bounded pages.
Use an article page's meta.updates_version, or data.version from the initial poll,
as the next updates since value. Counts include currently public first arrivals;
metadata edits and re-enabling previously public rows add none. Polling tokens
expire after 24 hours; HTTP 400 invalid_update_version requires an explicit restart
with since=initial. Polling is never cached. Public news responses now supply weak ETags. Send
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
paths receive no CORS. See [Stage 4.9](docs/phase-4-stage-4.9.md).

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

Full runs enforce Phase 3 acceptance without skipped gates. Linux/macOS use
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
