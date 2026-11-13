# Stage 5.2 — Query schemas, normalization and errors

Date: 2026-11-13. Starting commit: `57f5349`. The owner explicitly requested
Stage 5.2. Phase 4 performance/sign-off and hosted CI remain pending; this stage
does not mark them accepted.

## Delivered contracts

- `schemas/search.py`: SearchQuerySchema accepts only required q, optional
  category/publisher, limit and cursor. SearchListSchema reuses ArticleSchema
  and ordinary PageMetaSchema, without chronological updates_version metadata.
- `schemas/search_query.py`: shared strict query-text/page validation with
  deterministic structural → input text → cursor syntax precedence. It checks
  duplicates before copying a MultiDict and never mutates caller input.
- `schemas/publishers.py`: separate PublisherSearchQuerySchema for future
  explicit query mode. Existing PublisherQuerySchema remains paging-only, so
  current routes still reject q rather than advertising unimplemented search.
- `core/search.py`: model-free NFC input normalization and versioned query
  identity. Normalize/trim before measuring 2–200 Unicode code points, reject
  controls other than tab/CR/LF and invalid surrogate code points before trimming,
  and map remaining whitespace to ASCII spaces without collapsing runs. Quotes,
  exclusions, case and punctuation remain intact. Unicode format characters
  (category Cf) are not treated as control-code characters (Cc).
- `errors.py`: InvalidSearchQuery and InvalidPublisherQuery provide 400
  invalid_search_query/invalid_publisher_query through existing central handlers.
  Structural errors retain the existing global 422 policy; malformed cursors
  remain 400 invalid_cursor.

The identity helper accepts **already SQL-folded text**, bounds it to 4096 UTF-8
bytes, rejects empty/invalid folded text, and hashes normalization version plus
the exact folded bytes. It does not implement unaccent or parse web-search
operators in Python. Stage 5.3 must call public.search_fold_v1 with bound
SQLAlchemy parameters, then use query_identity consistently for cursor and cache
bindings. Publisher query mode must use the indexed lower/C-collation expression.
Endpoint, filter, rank and page/limit identities are supplied by later layers.

SQL-folded size is checked in the service after schema syntax validation and
before signature/binding checks. ADR 0010 now spells out that distinction.
Degenerate queries such as `!!!` or `-Tinubu` are structurally valid input here;
Stage 5.3 rejects them using PostgreSQL numnode/querytree rather than a custom
parser. Cursor signatures, expiry and snapshot existence likewise remain service
responsibilities; this stage validates bounded token syntax only.

No search route, publisher autocomplete, SQL query service, quota change or new
migration is registered by this stage. The existing tag query rules and public
publisher HTTP schema are unchanged. OpenAPI/frontend artifacts describe only
registered routes, so these unused schema additions expose no contract change.
No development database migration or image/dependency rebuild is needed.

## Verification

The initial focused test failed during collection because the new core module
did not exist. The final new-case run passed **68 tests in 5.52 seconds**.
Ruff lint/format passed on 195 files, strict mypy passed on 98 application files,
and all six import contracts are kept. Subsequent full regression results are
recorded below.
Tests exercise schema boundaries and mixed-error precedence, MultiDict duplicates,
NFC/NFD and whitespace behavior, preserved operators, publisher-mode compatibility,
byte-limited/versioned identities, response allowlists and test-only Smorest HTTP
error handling. Test blueprints do not register unfinished production endpoints.

```powershell
docker compose run --rm --no-deps api sh -c 'ruff check . && ruff format --check . && python -m mypy app && lint-imports'
docker compose run --rm --no-deps api pytest tests/unit/test_search_schemas.py tests/api/test_search_contracts.py -q --tb=short
```

The final mandatory run passed **862 tests, including 325 integration cases**,
with no skips/xfails, exit 0 in **342.21 seconds**. All 14 Phase 4 requirement
groups passed and the mandatory Phase 3 gates remain intact. The 54 existing
migration get_engine() deprecation warnings are unchanged from Stage 5.1.
The runner cleaned up its disposable services and network; development volumes
were never used.

`check-contracts.ps1` regenerated OpenAPI and frontend types **identically**;
no generated artifact diff is required. The existing fresh/repeated factory and
actual HTTP OpenAPI validation cases also passed in the full suite.

```powershell
./infra/scripts/test-backend.ps1 -PytestArgs @('--require-integration', '--phase3-evidence-dir=test-results/phase520-final', '--junitxml=test-results/phase520-final/all.xml', '-o', 'junit_family=xunit1', '-q', '--tb=short', '--show-capture=no')
./infra/scripts/check-contracts.ps1
```

See [tracked verification](evidence/phase5/stage520-verification.json) for executed
commands, source/artifact hashes and gate status. Raw JUnit, quality, cross-process
and acceptance evidence remain under ignored `backend/test-results/phase520-final/`.
Frontend build/audits, dependency audits, history scanning and performance were
not rerun for this stage; their earlier evidence remains historical.
Hosted CI remains owner-deferred with no configured
GitHub remote. Phase 5 services, protection and measured performance remain their
planned implementation stages.
