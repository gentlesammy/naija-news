# Phases 0–4: outage diagnosis and human completion checklist

Checked: 2026-11-13. The initial read-only diagnosis below identified stale
containers and an old database schema. Docker recovery was subsequently completed:
API, worker and beat were recreated from the verified current image, migrations
reached `c410001`, both API health endpoints passed, and the frontend displayed
Healthy. The three obsolete backend containers, unused scanner image and about
551 MB of build cache were removed. Persistent volumes were preserved and a
PostgreSQL backup was saved outside the repository. No image rebuild was needed
because the current image's requirements matched the working files exactly.
The remaining instructions are the repeatable operator runbook and phase gates.
The architecture calls these **phases**: Phase 0 contains foundation Milestones
1 and 2; `milestone3_plan.md` and `milestone4_plan.md` describe Phases 3 and 4.

## Why the frontend says Unavailable

The frontend is serving HTTP 200 at `http://localhost:3000`, but its server-side
request to `/api/v1/health` fails. Its configured `API_INTERNAL_URL` is the correct
Docker address, `http://api:5000`. The client uses `cache: "no-store"`; the page
displays Unavailable when that request fails.

Observed backend logs show:

```text
ModuleNotFoundError: No module named 'limits'
```

API, worker and beat containers still reference image `d58d4cd20923`. The current
`naijanews-backend:dev` tag points to `e39abf90d4ae…`. The current source bind mount
contains rate-limiter imports, but the old containers' installed dependencies do
not include them. `limits==5.8.0` and `flask-limiter==4.1.1` are already pinned in
the source requirements. Restarting those same containers does not install the
new dependencies or switch their image.

A second deployment gap exists: using the newer image, the read-only command
`docker compose run --rm --no-deps api flask --app wsgi db current` reported
`b2d90989359f`. The development database has not received the later migrations:

```text
b2d90989359f → c31a001 → c430001 → c410001 (current head)
```

The missing package causes the present startup failure. The old schema would
then prevent current application features from operating correctly after image
replacement. PostgreSQL and Redis themselves were healthy when checked.

Earlier passing tests used the newer backend image and disposable databases.
They did not recreate the development containers or migrate development data.
This explains how local correctness tests pass while this running stack fails.

## Recover the current development stack

Run each step separately and stop if any command fails.

1. Arrange a maintenance window and take a PostgreSQL backup of the existing
   ingestion database. Verify that the dump is usable and store it outside the
   repository. `c410001` creates indexes with write-conflicting table locks.
2. Check the existing `.env` privately. Preserve working database/Redis credentials
   and volumes. Do not overwrite it with `.env.example`; changing a password in
   `.env` does not change a password already stored in PostgreSQL. Active app
   secrets must have real values. Keep `REVALIDATION_ENABLED=false`.
3. From the repository root, stop application writers and build the shared image:

   ```powershell
   docker compose stop api worker beat
   docker compose build api
   ```

4. Apply the migration chain using that new image, with PostgreSQL and Redis still
   running. The one-off migration service uses the same connection settings:

   ```powershell
   docker compose run --rm --no-deps migrate
   ```

   Continue only after exit code 0. If `c31a001` reports normalized alias or mapping
   collisions, have the owner/editor resolve the listed data conflicts explicitly
   and retry. Preserve editorial assignments; do not bypass migration checks.

5. Recreate all three backend processes from the new shared image, then restart
   the existing frontend after backend healthchecks pass:

   ```powershell
   docker compose up -d --force-recreate --no-deps --wait --wait-timeout 180 api worker beat
   docker compose restart frontend
   ```

   `--no-deps` is appropriate here because steps 1–4 keep the existing database
   services running and apply migrations explicitly. For a fresh installation,
   configure its own `.env`, then use the normal `docker compose up --build -d`
   startup with dependency ordering.

6. Verify the running stack, database revision and actual endpoints:

   ```powershell
   docker compose ps -a
   docker compose exec -T api flask --app wsgi db current
   Invoke-RestMethod http://localhost:5000/api/v1/health
   Invoke-RestMethod http://localhost:5000/api/v1/health/ready
   Invoke-RestMethod 'http://localhost:5000/api/v1/articles?limit=1'
   Invoke-RestMethod 'http://localhost:5000/api/v1/updates?since=initial'
   docker compose exec -T api flask --app wsgi feeds status
   ```

   Expect `c410001 (head)`, HTTP 200 from both health endpoints, successful public
   reads, healthy API/worker/beat containers, and Healthy after reloading
   `http://localhost:3000`. Readiness must report both database and Redis as `ok`.
   Worker ping and beat heartbeat checks must also pass; API liveness alone does
   not establish ingestion health.

7. For a genuinely unseeded database, review `flask seed --dry-run`, then run
   `flask seed` through the API container if launch data is needed. Existing
   installations do not need a data reset. Normal seeding preserves editorial
   values and does not activate D18 drafts. Review feed failures before choosing
   any live publisher fetch; ordinary tests use recorded feeds.

Do not use `docker compose down -v`, delete development volumes, or run integration
fixtures/benchmark loaders against this database. The test and benchmark runners
create separate disposable services.

For host-based development, the observed Redis mapping is port **6381**; align
host `REDIS_URL` and Celery URLs with that mapping. Docker processes use the
internal `redis:6379` address supplied by Compose. A host-run frontend uses
`API_INTERNAL_URL=http://127.0.0.1:5000`; a container frontend uses `http://api:5000`.

## What remains for each phase

| Phase | Current recorded status | Remaining human action |
|---|---|---|
| 0 — foundations/tooling, Milestones 1–2 | Accepted complete in the current architecture | Restore the running stack above. No reimplementation or new acceptance of an old historical review is required. |
| 1 — models and launch seeds | Recorded complete | Apply the existing migration chain to this development database; verify existing seed/editorial data. Seed only if needed. |
| 2 — ingestion | Recorded complete | Verify worker/beat and inspect feed status after recovery. Earlier live-publisher evidence is historical. |
| 3 — classification, clustering, cache/refresh sender | Implemented; formal hosted acceptance and owner sign-off remain pending | Review quality evidence and limitations, retain or explicitly revise the D18 deferral, obtain green hosted CI and record Phase 3 sign-off. |
| 4 — public read API | Implemented locally; acceptance incomplete | Resolve measured latency failures, obtain green hosted correctness/contract CI, attach performance evidence and record Phase 4 sign-off. |

Current local evidence is **784 passing backend tests, including 315 integration
cases**, with no skips/xfails. Static, contract, frontend and configured audit gates
passed in the recorded run. See [verification](phase-4-verification.md) for actual
conditions and the existing moderate frontend advisory. These are local results,
not a hosted CI run or a claim that the development services were upgraded.

## Owner and reviewer steps to close the outstanding gates

1. **Review and commit the current implementation.** The checkout has uncommitted
   Stage 4.10–4.11 changes and no Git remote. Review the code, migration, generated
   contracts, ADRs and evidence on the feature branch. Use Conventional Commits.
   Do not push changes directly to `main`.
2. **Provide a GitHub repository and enable hosted CI.** The owner must end the
   existing hosted-CI deferral to satisfy the current completion criteria. Set up
   the accepted `main` base and remote, push the feature branch, and open a PR.
   Configure the repository's required checks and approve Actions as required by
   the account/organization. Test jobs use disposable service credentials and do
   not need production database secrets.
3. **Obtain a green run of `.github/workflows/ci.yml` from a fresh Linux checkout.**
   Backend Python 3.12/3.13 jobs, mandatory PostgreSQL/Redis integration, frontend
   build/tests, dependency/security scans, Git-history scan and OpenAPI/type drift
   checks must pass. Keep `.gitattributes` and the clustering corpus's LF bytes;
   the current integrity gate verifies its committed digest. Do not rewrite the
   digest or weaken required tests to obtain a green run.
4. **Retain and review hosted evidence.** Attach the run URL and `phase-4-acceptance`
   artifact to the PR/handoff. Review JUnit, all mandatory requirement groups,
   development/holdout clustering metrics, both assignment races, migration
   round trips and the independent-process refresh proof. The labelled fixture's
   documented limitations still apply; passing it is not a production-wide
   quality guarantee.
5. **Resolve the performance failures with developer work and a controlled lab.**
   Container recovery does not fix these measured engineering gaps. The final
   concurrency-1 results include cold articles at **109.67 ms p95** against
   **<100 ms**, and polling at **23.82/30.67/53.34 ms p95** for 0/100/10,000 arrivals
   against **<20 ms**. Filtered/continuation and concurrency-4 scenarios also fail;
   the full matrix is in the verification report. Have the developer profile and
   improve the read paths, then rerun the same isolated workload without concurrent
   builds/tests:

   ```powershell
   ./infra/scripts/benchmark-backend.ps1 -Samples 300 -Warmup 20 -Concurrency @(1, 4) -PauseDevelopment
   ```

   Alternatively, dispatch `.github/workflows/public-api-performance.yml` on an
   appropriately controlled runner. Retain hardware/limits, fixture counts, raw
   samples, plans and the successful exit status. Review all required scenarios;
   retain failed runs and the logging/transport limitations in the report.
6. **Confirm D18's scope.** The owner already deferred activation. That deferral
   is an explicit recorded decision, not a missing secret or an instruction to
   activate drafts. If keeping it, carry it into sign-off. If changing it, review
   `backend/seeds/review/phase3_tags.proposed.yaml` and
   `phase3_alias_metadata.proposed.yaml`; a developer must then implement an
   explicitly approved update preserving editorial values and locked stories.
7. **Record Phase 3 and Phase 4 sign-off explicitly.** Link the accepted commit/PR,
   green hosted run, quality evidence and passing benchmark evidence in the
   handoffs/plan. Update current status summaries when those gates actually pass.
   Historical files saying "Phase 4 has not started" describe their earlier
   checkpoints; use the current architecture and Phase 4 report for today's state.
   Begin Phase 5 only after Phase 4 sign-off.

For repeatable local correctness and contract evidence before publication:

```powershell
./infra/scripts/test-backend.ps1
./infra/scripts/check-contracts.ps1
```

The full CI-equivalent commands are in [AGENTS.md](../AGENTS.md) and the
[verification report](phase-4-verification.md). Hosted deferral can remain in
force at the owner's discretion, but the existing formal CI/sign-off completion
criteria then remain open.

## Boundaries that do not block Phases 0–4

The public frontend is deliberately a health shell. News pages are Phase 7;
search is Phase 5; trusted image storage/proxying is Phase 6; admin authentication
and dashboard features are Phase 8; AWS/domain/TLS/deployment/backups automation
are Phase 9. They do not need implementing to close Phases 0–4.

Keep the refresh sender disabled until the signed Phase 7 receiver and external
nginx denial of `/internal/*` exist. Do not enable it to repair the health shell.
D18 can remain deferred as recorded. Never claim Phase 4 completion while its
performance or hosted acceptance criteria are still outstanding.
