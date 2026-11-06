# NaijaNews

A Nigerian news aggregator: headlines from approved publishers, grouped by category and story, always linking back to the source. Design: [architecture.md](architecture.md). Conventions: [AGENTS.md](AGENTS.md).

**Status:** Phases 0–2 are complete (foundations, core models/seeds, and ingestion). Phase 3 Stages 3.0–3.7 add classification, clustering proposals, atomic classified saves, aggregate/review persistence, commit-only cache versions, and signed refresh delivery with distributed debounce and bounded retries. See [fresh verification and enablement](docs/phase-3-stages-3.6-3.7.md). Explicit classification enables assignment; full pipeline, duplicate updates, and retention integration remain Stage 3.8. Refresh delivery defaults to disabled until the Phase 7 receiver exists; cache versions still publish. See [milestone3_plan.md](milestone3_plan.md), [Stage 3.5 contracts](docs/phase-3-stage-3.5.md), [Stage 3.4 fixture limitations](docs/phase-3-stage-3.4.md), and [ADR 0002](docs/adr/0002-phase-3-implementation-contracts.md). The public frontend remains a health shell.

Fresh verification: **401 backend tests pass, including 150 integration tests**, strict mypy passes on 61 files, and all six import contracts pass.

Stage 3.1 adds migration `c31a001`; apply it before using the updated models on an existing database. It stops on conflicting normalized aliases/mappings for explicit resolution. Dictionary expansion and acronym/ambiguity annotations remain review drafts; normal seeding preserves the current 81 tags and existing editorial edits.

## Run with Docker (recommended)

```bash
cp .env.example .env        # then replace every "change-me" value
docker compose up --build
```

| URL | What |
|---|---|
| http://localhost:5000/api/v1/health | Liveness |
| http://localhost:3000 | Frontend health placeholder |
| http://localhost:5000/api/v1/health/ready | Readiness (PostgreSQL + Redis) |
| http://localhost:5000/docs | Swagger UI |
| http://localhost:5000/api/v1/openapi.json | OpenAPI 3 document |

Postgres and Redis are published on `127.0.0.1` only (ports 5432 and 6380). `migrate` runs `flask db upgrade` once, and `api`, `worker`, and `beat` start after it succeeds. Backend services share one dev image; the frontend image installs only packages needed to run Next.js.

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
