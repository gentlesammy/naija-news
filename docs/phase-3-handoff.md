# Phase 3 handoff — Stages 3.9 and 3.10

Date: 2026-11-08. Implementation is ready for review through Stage 3.10.
**Phase acceptance remains pending the first green hosted CI run and owner sign-off.**
This checkout has no Git remote or PR, so no hosted run/PR URL is claimed and
Phase 4 has not started. [Architecture §15](../architecture.md)
requires sign-off before the next phase. D18 seed activation remains an explicit
owner decision; review drafts have not been loaded.

## Reproducible integration gates

`.github/workflows/ci.yml` now has a dedicated Python 3.12 integration job with
PostgreSQL 16 and Redis 7 services. `tests.prepare_database` requires both test URLs
and initializes `pg_trgm`/`unaccent`, then Alembic upgrades the disposable database.
The existing Python 3.12/3.13 unit/lint/audit jobs, frontend checks, generated
contract checks, and pinned Git-history scan remain configured.

`--require-integration` rejects missing test URLs, an empty integration selection,
missing acceptance modules/cases, skips, and expected failures. Both development
and holdout quality cases, both independent-connection assignment races, and the
cross-process refresh test are required by name. Ordinary targeted runs can omit
the option; unit-only jobs explicitly select `-m "not integration"`.

The full Windows runner defaults to mandatory gates. The new Bash runner uses the
same standalone Compose file, random project/credentials, and disposable tmpfs
services. Both propagate failure and clean up; neither combines test and development
Compose. `make test-integration` invokes the strict integration suite, and `make ci`
now includes it. Bash needs Docker Compose and OpenSSL; Windows uses PowerShell.
Recorded RSS/sitemap pipeline dates are frozen in tests so fixtures do not expire
when CI runs later.

The CI job emits JUnit plus `clustering-development.json`,
`clustering-holdout.json`, and `cross-process-refresh.json` into
`backend/test-results/`. The always-run artifact step publishes
`phase-3-integration` for 14 days, including failure diagnostics. The directory is
ignored by Git. Locally, `--phase3-evidence-dir` selects a writable artifact folder.

The service configuration follows [GitHub service-container networking](https://docs.github.com/en/actions/tutorials/use-containerized-services/use-docker-service-containers).
Workers use Celery's [testing worker helper](https://docs.celeryq.dev/en/stable/reference/celery.contrib.testing.worker.html)
inside separate spawned processes; no new runtime or test dependency was needed.

## Real asynchronous dispatch evidence

`test_revalidation_process.py` starts two independent processes, each with its own
Flask application, Celery worker, Redis connection, and database connections.
The production scheduler publishes through the real Redis broker on `celery`;
eager execution is disabled. Thirty actual article saves/outer commits coalesce
into one broker message and one signed internal HTTP request containing 33 tags.
The child observer sees all 30 committed rows through a PostgreSQL backend PID
different from the producer's. The HMAC is checked, pending state drains, and both
workers shut down cleanly.

Producer deadlines are aligned using the existing injected-clock parameter, while
consumers keep Redis server time and the real ten-second window. This makes the
burst deterministic without replacing task publication or running tasks eagerly.
Publisher/frontend HTTP remains process-locally mocked with respx; this is not a
live Next.js receiver or deployment smoke test. Existing real-Redis tests separately
cover simultaneous consumers, late arrivals, expired owners, failed publication,
and bounded HTTP/crash retries.

## Acceptance evidence map

| Requirement | Executed evidence |
|---|---|
| Category precedence and manual provenance | [category tests](../backend/tests/unit/ingestion/test_category_resolution.py), [classified persistence](../backend/tests/integration/test_atomic_assignment.py) |
| Tinubu/CBN/Abuja and whole-word aliases | [classifier](../backend/tests/unit/ingestion/test_stage5_classify.py), [alias tests](../backend/tests/unit/ingestion/test_alias_tagging.py), [pipeline fixtures](../backend/tests/integration/test_stage38_pipeline.py) |
| Precision ≥ 0.90 and recall ≥ 0.70 | [real PostgreSQL proposer evaluation](../backend/tests/integration/test_clustering_quality.py), development and holdout JSON |
| Three outlets join, unrelated coverage stays separate | [assignment tests](../backend/tests/integration/test_atomic_assignment.py) |
| Concurrent related/identical saves serialize | Both independent-connection assignment race cases |
| Locked membership/manual leads remain respected | Assignment and [retention maintenance](../backend/tests/integration/test_stage38_retention.py) |
| Outer commit/savepoint/rollback/cache lifecycle | [cache transaction tests](../backend/tests/integration/test_cache_transactions.py) |
| Thirty committed saves produce one refresh | [real broker and independent workers](../backend/tests/integration/test_revalidation_process.py) |
| Debounce, retry, crash, and late-arrival behavior | [Redis state-machine tests](../backend/tests/integration/test_revalidation.py) |
| Seven stages, replay, held/rejected entries, failures | [pipeline regressions](../backend/tests/integration/test_pipeline.py), Stage 3.8 pipeline tests |
| URL merge and named uniqueness recovery | Stage 3.8 pipeline and assignment tests |
| Retention lead/non-lead repair and SELECT-only preview | Stage 3.8 retention tests and [original retention suite](../backend/tests/integration/test_retention.py) |
| Migration upgrade/downgrade/upgrade and schema comparison | [Stage 3.1 migration tests](../backend/tests/integration/test_phase31_migration.py) |
| Missing/skipped gates cannot pass CI | Seven isolated-interpreter [guard tests](../backend/tests/unit/test_phase3_gates.py) |

Measured quality from the unchanged fixture:

| Split | Pairs | Precision | Recall | TP | FP | FN | TN |
|---|---|---|---|---|---|---|---|
| Development | 200 | 0.9483 | 0.7333 | 55 | 3 | 20 | 122 |
| Holdout | 100 | 0.9231 | 0.8571 | 12 | 1 | 2 | 85 |

The JSON artifacts include every scored pair and the false-positive/negative IDs.

## Final local verification

| Check | Result on 2026-11-08 |
|---|---|
| Mandatory full backend suite, Python 3.12.16 | **432 passed**, including **173 integration** and 259 unit/API cases; zero skips/failures; 406.79 seconds |
| PostgreSQL/Redis and migrations | Real disposable PostgreSQL 16/Redis 7; extension setup and upgrade/downgrade/upgrade/schema comparison pass |
| Real asynchronous boundary | Two spawned worker processes; 30 committed rows → one broker message → one signed request covering 33 tags |
| Ruff lint and formatting | Pass; 128 files formatted |
| Strict mypy / import contracts | 64 application files; six contracts kept |
| Bandit / backend dependency audit | Pass; no known dependency vulnerabilities |
| Frontend lint / types / formatting | Pass |
| Frontend tests / production build | Two tests pass; build passes |
| Frontend high-severity audit threshold | Pass; one existing moderate advisory |
| OpenAPI and generated frontend types | Regenerated with zero Git diff; cold-process regression passes |
| Workflow syntax | actionlint 1.7.11 passes |
| Shell runner lifecycle | Real-service success and intentional missing-path exit 4 both clean up correctly |
| Secret scans | Pinned Gitleaks: 12 existing commits and pending tracked/new-file content; no leaks |
| Whitespace | Tracked and new-file checks pass |

The nine new cases are the real process test, seven negative/positive CI guard
cases, and the cold-start contract regression. The 24 warnings are the existing
Alembic `get_engine()` deprecation warnings. JUnit independently reports 432 cases,
173 integration cases, zero skips, and zero failures. Final JSON metrics match the
table above. The runner exits successfully and removes its disposable containers
and network; development volumes remain intact.

Python 3.13 is configured in hosted unit CI but was not executed locally. Neither
the GitHub runner nor artifact upload was executed from this remote-less checkout.
Local equivalence and workflow lint do not satisfy the outstanding hosted
acceptance/sign-off requirement.

The unchanged 300-pair fixture remains a component regression with recorded labels,
feed-default categories, and fixture entity annotations. It does not establish
unbiased production quality or erase the exposed first-pass holdout limitations in
[Stage 3.4 evidence](phase-3-stage-3.4.md). Thresholds remain join 0.30, suggestion
0.25, with weights 0.6 title / 0.4 tags; no labels or thresholds were retuned here.

## Operational handoff

Final contract verification exposed a pre-existing cold-start inconsistency:
Flask-Smorest registered its error schema before the factory selected ProblemSchema.
The factory now selects the schema before extension initialization. A fresh-process
regression failed before the fix and passes afterward for first/repeated factories
and the committed spec. Regenerated OpenAPI and frontend types match Git exactly;
the public contract is unchanged.

Read [ADR 0002](adr/0002-phase-3-implementation-contracts.md),
[Stage 3.8](phase-3-stage-3.8.md), and the
[cache/signing protocol](phase-3-stages-3.6-3.7.md) for the exact contracts.

- **Database:** apply migration `c31a001` before running the current models on an
  existing database. It refuses normalized alias/mapping collisions for explicit
  resolution. No new migration is introduced in these final stages. Tested
  downgrades are recovery evidence; reverting a deployed schema also requires
  compatible application code and the normal backup/restore procedure.
- **Classification:** each entry selects up to two automatic categories; additive
  URL merges may accumulate more. Manual positive links are preserved. GUID/content
  duplicate skips remain unchanged. Manual negative exclusions are not stored yet.
- **Dictionary:** the default 81-tag dictionary and editorial edits remain intact.
  Expansion/acronym/ambiguity drafts in `seeds/review/` still need D18 review. Rule
  tests use explicit alias metadata; they do not activate those drafts in live data.
  Committed Tag/TagAlias ORM mutations publish `v:tag_dictionary`; raw SQL/Core
  writers must register intent. The loader retains its 60-second fallback age.
- **Stories:** publicly eligible members alone contribute to aggregates. New
  assignment, duplicate maintenance, retention, and feed auto-disable share the
  advisory-lock ordering and READ COMMITTED requirement. Preserve valid locked
  manual leads. Phase 4 must calculate decay at read time too.
- **Cache:** register scalar scopes before committing. Future keys/ETags must use
  `read_versions(...).identity`, including server/generation/epoch identity, not
  bare counters. Phases 4/7 must enforce the hard 60-second data age across cache
  layers and bypass caching when versions cannot be read.
- **Refresh:** `.env.example` documents `REVALIDATION_ENABLED=false`, the fixed
  frontend origin, and a placeholder shared secret. Keep delivery off until the
  Phase 7 receiver and external `/internal/*` denial exist. Enabled delivery needs
  a non-placeholder secret ≥32 characters. Restart API/worker/beat together after
  changing configuration. The receiver must verify exact bytes in constant time
  and reject timestamps outside ±60 seconds. No receiver is implemented here.
- **Failures:** post-commit Redis/HTTP failures cannot undo saved news. Delivery is
  best-effort, with bounded retries and a recovery sweep; there is no durable
  database outbox or exactly-once guarantee. Partial fetch runs keep old validators
  so failed entries can retry without duplicating committed articles.
- **Media/history:** image sources remain pending metadata. No media task, S3
  operation, historical reclassification, or bulk reclustering was added. Existing
  development ingested data was not changed. Any backfill needs a separately scoped,
  bounded, restartable operation preserving manual edits and locked stories.

## Run and review

```powershell
# Windows, repository root; requires the existing backend development image.
./infra/scripts/test-backend.ps1
# Targeted debugging can omit strict acceptance coverage:
./infra/scripts/test-backend.ps1 -PytestArgs @('tests/integration/test_revalidation_process.py')
```

```bash
# Linux/macOS, repository root; standalone disposable services.
bash ./infra/scripts/test-backend.sh --require-integration -m integration
make ci
```

For CI-equivalent artifacts, use `--require-integration`,
`--phase3-evidence-dir=test-results`, `--junitxml=test-results/integration.xml`, and
`-o junit_family=xunit1` with the complete integration selection. Artifact directories
must be writable by the test process; container binds on Linux retain host ownership.
Fresh OpenAPI and generated frontend types must match Git exactly.

The implementation history is in local commits through `b38950f` (Stage 3.8),
including `1145fa9` (cache/refresh) and `bd289c0` (atomic story persistence).
Stages 3.9–3.10 changes are uncommitted until requested. There are no PR references
because this checkout has no remote. Before Phase 4, publish/review these changes
through a PR, attach the hosted artifact/run URL, resolve D18 activation explicitly,
and obtain phase sign-off. Do not interpret local test success as hosted acceptance.
