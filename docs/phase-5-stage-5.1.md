# Stage 5.1 — PostgreSQL search storage

Date: 2026-11-13. Starting commit: `3a81bab`. The owner's request to implement
Stage 5.1 authorizes this application work while the named Phase 4 performance,
hosted CI and owner sign-off gates remain pending. It does not mark them passed.
The Stage 5.0 report describes the earlier authorization boundary historically.

## Delivered storage

New migration **c510001**, following **c410001**, adds:

- `public.search_fold_v1(text)`: SQL, immutable, strict, parallel safe, security
  invoker, restricted `search_path=pg_catalog`. Explicitly calls the public
  unaccent function/dictionary after NFKD and removal of U+0300–U+036F marks.
- Stored, non-null `articles.search_vector`: positioned `simple` vectors with
  title weight A and nullable summary weight B, plus GIN `ix_articles_search_vector`.
- GIN `ix_publishers_name_search_trgm` on
  `lower(public.search_fold_v1(name) COLLATE "C")` with `public.gin_trgm_ops`.

The Article ORM column uses PostgreSQL TSVECTOR and Computed(persisted=True),
deferred on ordinary ORM reads. Publisher metadata describes the same index;
the migration explicitly binds its public function, while metadata uses the
unqualified spelling returned by PostgreSQL reflection. Standard application
schema resolution is public. No handwritten value should be assigned to the
generated vector. Existing public serializers still expose only their allowlist.

Both shared extensions are checked/created for existing databases. The migration
rejects non-UTF8 encoding and existing extension placement outside public with
an explicit error, rather than relocating shared extensions automatically.
Downgrade drops the two new indexes, generated column and wrapper in dependency
order, preserving shared extensions, article/source rows and editorial links.

The lowercasing input explicitly carries C collation; future publisher matching
must use the exact expression in ADR 0010 to match this index. PostgreSQL's C
case rules apply after accent folding. This stage does not add publisher query
arguments, ranking services, search routes, caches or rate policy changes.

## Deployment and rollback

Use a maintenance window on a populated database. Adding the stored generated
column rewrites article data under an ACCESS EXCLUSIVE table lock; normal GIN
index builds also block writes. Allow disk space for the rewritten table, indexes
and WAL, and measure the actual lock/runtime cost on a representative restored
database before production rollout. The small disposable tests establish
correctness, not production lock duration or Phase 5 latency acceptance.

The migration role needs ownership/ALTER privileges for the tables and CREATE
on public for the function. If an extension is absent, PostgreSQL's trusted
extension installation requires CREATE on the database and available extension
packages; use an appropriately privileged migration role. Retain usage/execute
rights for the runtime role on public and the wrapper/unaccent functions. Do not
grant the runtime role migration privileges just to run ingestion.

1. Stop old API/worker/beat writers as appropriate for the maintenance window.
2. Take and validate a PostgreSQL backup and record the current Alembic revision.
3. With the updated backend source/image, run
   `docker compose run --rm --no-deps migrate` (equivalent: `flask --app wsgi db upgrade`).
4. Confirm `flask --app wsgi db current` reports c510001 and resume updated
   processes. Existing rows are computed by PostgreSQL during upgrade; no
   separate ingestion/reindex job is required.
5. For rollback, stop the updated processes and prepare the previous application
   version first. Run `flask --app wsgi db downgrade c410001` from the version
   containing this migration, then start the compatible previous code. Never
   drop the column while updated writers still expect its RETURNING/default data.

Do not remove development volumes to apply this migration. This implementation's
verification uses disposable services only; it does not migrate the running
development stack. Apply the migration before exercising updated ORM writers
against that database.

## Immutable normalization maintenance

The immutable declaration is an operational promise: retain the v1 function,
installed PostgreSQL/unaccent rules and dictionary configuration that produced
the stored data. Do not edit unaccent.rules or ALTER the dictionary in place.
Record/pin the tested PostgreSQL image digest in deployment release metadata;
the development compose tag alone is not a pin of dictionary contents.

Changing normalization requires a reviewed migration/versioned function,
recomputing every stored article vector (recreating the computed expression or
performing a controlled base-column rewrite), rebuilding the affected publisher
expression index, and refreshing planner statistics. REINDEX alone does not
recompute a stored generated column. Invalidate affected public cache/snapshot
identities after the maintenance transaction; do not publish versions before
commit. A GET never repairs vectors. Extension/rules upgrades need the same
review even if their SQL function signature is unchanged.

## Verification

The initial regression run failed as intended with UndefinedFunction for
public.search_fold_v1. The initial focused implementation run passed storage
behavior but caught a model/reflection index mismatch; its fix retains the
existing full compare_metadata assertion, without a suppression or skip.

The full mandatory run passed **794 tests (325 integration), with no skips or
xfails**, exit 0 in **392.56 seconds**. All 14 Phase 4 requirement groups passed,
retaining the Phase 3 mandatory gates. The 54 warnings are existing migration
`get_engine()` deprecations, including the extra round trips in this stage.
The final storage module passed all **10 cases**; the earlier storage/metadata
round-trip run passed **11 cases**. Ruff lint and format passed on 190 files,
strict mypy on 95 application files, and all six import contracts are kept.
See [tracked verification](evidence/phase5/stage510-verification.json) for source
and raw-artifact hashes, commands, case names and gate status. Raw JUnit, quality,
acceptance and cross-process artifacts remain in ignored
`backend/test-results/phase510-final/`.

Tests use
standalone docker-compose.test.yml with unique disposable PostgreSQL/Redis
services and never development volumes; cleanup completed. No dependency/image rebuild is required:
the existing dev image supplies the pinned packages and mounts this source.

```powershell
./infra/scripts/test-backend.ps1 -PytestArgs @('tests/integration/test_search_storage.py', 'tests/integration/test_phase31_migration.py', '-q', '--tb=short')
./infra/scripts/test-backend.ps1 -PytestArgs @('--require-integration', '--phase3-evidence-dir=test-results/phase510-final', '--junitxml=test-results/phase510-final/all.xml', '-o', 'junit_family=xunit1', '-q', '--tb=short', '--show-capture=no')
docker compose run --rm --no-deps api sh -c 'ruff check . && ruff format --check . && python -m mypy app && lint-imports'
```

The tests cover canonical/decomposed accents, compatibility characters, quote/
exclusion preservation, null summary, new ORM inserts and committed title/summary
edits, weighted lexemes, populated backfill, extension recreation, function
properties/search-path isolation, index preservation and migration/model drift.
Search HTTP contracts and 100k-row performance remain later stages. No API
schema changed, so OpenAPI/frontend types require no regeneration in Stage 5.1.
Hosted CI remains deferred, with no remote configured.
Frontend builds, dependency audits, history scanning and benchmarks were not
rerun for this backend storage change; their prior results remain historical.
