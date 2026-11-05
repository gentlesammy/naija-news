# Phase 3 Stage 3.0 — Baseline and implementation handoff

Date: 2026-11-05 (Africa/Lagos). Branch: `feat/phase-3-baseline`, created from `main`.

Stage 3.0 establishes verification evidence, disposable test execution, transaction ownership, and the decisions needed before Stage 3.1. Runtime classification, clustering, invalidation, revalidation, and their schema changes are not implemented by this stage.

## Verification evidence

The baseline used the existing `naijanews-backend:dev` image: Python **3.12.16**, pytest **9.2.0**. No backend dependency changes were needed.

| Check | Result |
|---|---|
| `docker compose run --rm --no-deps api python -m pytest -m "not integration"` | **153 passed, 36 deselected**, 28.25 s |
| `./infra/scripts/test-backend.ps1` | **189 passed, zero skipped/deselected**, 77.14 s; includes all 36 integration tests |
| Migration on the empty isolated test DB | Upgrade to `b2d90989359f` succeeded before pytest |
| `ruff check .` in backend image | Pass |
| `ruff format --check .` in backend image | Pass; 85 files already formatted |
| `python -m mypy app` in backend image | Pass; **48 source files** |
| `lint-imports` in backend image | Pass; **six contracts kept**, zero broken |
| `bandit -r app -q` | Pass |
| `pip-audit -r requirements.txt -r requirements-dev.txt` | Pass; no known vulnerabilities |
| `pnpm --dir frontend install --frozen-lockfile` | Pass; lockfile unchanged. The optional pnpm update check had a certificate warning; dependency installation exited zero. |
| Frontend `lint`, `typecheck`, `format:check` | Pass |
| Frontend `test` | Pass; **2 tests** |
| Frontend `build` | Pass; Next.js 16.4.3 production build |
| Frontend `audit --audit-level high` with `NODE_OPTIONS=--use-system-ca` | Pass at the configured threshold; **one moderate advisory** reported |
| Runner failure-path check with an intentionally missing test path | Pass; pytest exit **4** propagated, and the second test project's containers/network were removed |

This executes the checks represented by `make ci` using Windows/Docker equivalents, plus the explicit real-service integration suite. GitHub Actions and a fresh Git-history Gitleaks scan were not run in this stage. No Git remote is configured in this checkout, so there is no hosted CI result or remote PR to cite. No API schema/route changed, so OpenAPI/type regeneration was not required. No Phase 3 quality scores are claimed: the labelled clustering gate is future work.

## Disposable test execution

`docker-compose.test.yml` is a **standalone** Compose file, never an override for the development file. `infra/scripts/test-backend.ps1` creates a random project name and credentials for each invocation, starts healthy dependencies, applies migrations, invokes pytest, and cleans up in `finally` while returning the test exit code.

- PostgreSQL 16 uses database/user `naijanews_test`, a fresh tmpfs data directory, and the existing extension-init SQL.
- Redis 7 uses its own test container, authentication, database 15, and tmpfs storage with persistence disabled.
- No dependency ports are published. The project network is internal. No development database/Redis named volume is mounted.
- The test container has fixed test-service hosts and `APP_ENV=testing`; it does not inherit the development environment file. Test URL values cannot be redirected by a host `TEST_DATABASE_URL` or `TEST_REDIS_URL`.
- Credentials are generated/restored in the runner process, never written to an env file or printed by the runner. Required variable names are documented with placeholders in `.env.example`.
- Existing integration fixtures truncate tables with `RESTART IDENTITY CASCADE` before/after tests. This is destructive to their selected database; isolation is essential. The fixture also catches cleanup errors, so a green result must not be used as evidence that arbitrary manually supplied targets are safe.

From the repository root:

```powershell
# Build first if the backend dev image is absent or its dependencies changed.
docker compose build api
./infra/scripts/test-backend.ps1
# Narrow a subsequent run when needed:
./infra/scripts/test-backend.ps1 -PytestArgs @('-m', 'integration')
```

Each invocation owns a separate project; parallel invocations do not share databases. Do not pass the test file and development file together to Compose. Both the successful suite and an intentionally failing pytest invocation removed their dependency containers and networks. The failure run used a missing path, propagated pytest's exit 4, and was checked by the calling shell; it is a runner lifecycle test, not a failing application test.

## Current execution and transaction map

```text
Celery beat
  -> tasks.ingestion.schedule_due_feeds_task
       -> services.publishers.get_due_feed_ids (read only)
       -> enqueue ingestion.fetch_feed on ingestion queue
  -> tasks.ingestion.fetch_feed_task
       -> ingestion.scheduler.fetch_feed_with_lock (Redis per-feed mutex)
       -> ingestion.pipeline.run_pipeline
            -> stages.fetch.fetch_source -> core.security.safe_fetch
            -> stages.parse.parse_source -> source adapter
            -> stages.validate.validate_entry
            -> stages.dedup.check_duplicate -> services.articles.find_duplicate
            -> stages.save.save_article -> services.articles.save_article
```

The CLI's `flask feeds fetch` calls `run_pipeline` directly, bypassing the scheduler's Redis-lock wrapper. The maintenance task calls `ingestion.retention.prune_expired_data`; the seed CLI calls `services.seed.seed_all`. CLI parity/locking must be considered when touching these paths later; it is not silently changed in this baseline stage.

| Mutation | Current owner | Planned transaction owner during later refactor |
|---|---|---|
| Create `FetchRun` | `ingestion.pipeline.run_pipeline` commits | New `services.publishers.start_fetch_run` commits its own short transaction |
| Record 304/fetch error/parse error/success and feed schedule | `run_pipeline` commits | New `services.publishers.finish_fetch_run` owns the short feed/run-state transaction; preserve status/backoff behaviour |
| Store rejected entry | `run_pipeline` commits | New `services.publishers.record_rejected_item` owns a short transaction |
| Find duplicate and merge URL-level category | `services.articles.find_duplicate` flushes a savepoint; caller pipeline commits | Keep lookup explicit; a service-level duplicate update operation owns any metadata commit and invalidation intent |
| Save new article, flags, default category, image record, singleton cluster | `services.articles.save_article` releases savepoint and commits | Same owning service, expanded to full classification, locked cluster assignment, review writes, and cache intent in one outer transaction |
| Candidate lookup/cluster aggregate updates | Not implemented | `services.clustering` / `services.stories` flush only; article save owns the commit and advisory lock |
| Cache/dictionary invalidation and refresh publication | Not implemented | Register intent inside the owner transaction; `core.cache` acts only after successful outer commit, never at savepoint release |
| Article/log prune and cluster repair | `ingestion.retention.prune_expired_data` commits; dry run rolls back its savepoint | Move transaction/queries to `services.retention.prune_expired_data`; keep an ingestion entry point and thin task/CLI delegation |
| Seed inserts | `services.seed.seed_all` commits or rolls back dry run | Retain that service owner; register dictionary-version intent for committed additions in Stage 3.6 |

Future helper names above are the agreed responsibility split, not existing functions. No route, task, core helper, classifier, or nested cluster/review helper independently commits an article transaction. No HTTP work belongs inside the clustering lock.

## Resolved implementation contracts

[ADR 0002](adr/0002-phase-3-implementation-contracts.md) is the reviewable decision record for all seven Stage 3.0 questions:

1. Two automatic categories per entry; default → mapped → keyword precedence; stable ties; cross-feed merges remain additive and manual provenance survives.
2. Explicit acronym/ambiguity flags on aliases; short aliases need acronym eligibility; ambiguous tags need a different unambiguous tag's evidence. Owner review of D18 seed changes remains required before activation.
3. Minimal ingestion `ReviewItem` persistence in Stage 3.1, with idempotent open items and no admin routes/workflows.
4. Bounded daily unmapped-label observations, unique per feed/label/URL/day, with 30-day retention and explicit article-day count semantics.
5. Eligible visible content drives public candidates and aggregates; held/hidden content is isolated; locked membership/manual leads are preserved.
6. Hard 60-second freshness through cache layers, with generation time preserved. Future HTTP responses use `must-revalidate` rather than a five-minute stale-serving allowance.
7. Signed internal revalidation uses a distinct fixed-destination helper **inside `core/security.py`**. It permits no caller URL/redirect and changes no publisher guard. The sender is disabled until its receiver exists.

## Documentation drift and known limitations

- Architecture's opening 176-test/46-file count and README's foundation-only checkpoint were stale. The fresh measured baseline is 189 tests/48 files. The old Phase 0 verification table is preserved and explicitly labelled historical.
- The five-minute Redis TTL and HTTP stale-serving allowance contradicted the claimed 60-second fallback. ADR 0002 aligns the future consumer contract; no runtime read cache exists yet to fix.
- The architecture's descriptive `default` queue is not the worker's actual queue name (`celery`). The later sender must use a consumed queue.
- The complete seven-stage orchestrator is a target: current code has no stage 5/7 callable. Stage 6 currently makes singleton clusters.
- Existing cleanup catches truncation errors, and pipeline/retention own some commits outside services. These are recorded baseline constraints for later targeted work, not new guarantees.
- Phase 2 live-publisher results were not rerun; no publisher requests were made by this baseline. Phase 3 clustering precision/recall, hooks, debounce, and receiver guarantees remain unimplemented.
