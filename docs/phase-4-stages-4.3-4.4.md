# Stages 4.3–4.4: Articles and public discovery

Date: 2026-11-10. Local implementation and verification complete.
Hosted CI, final phase sign-off, and D18 activation remain deferred by the owner.

## Delivered behavior

| Endpoint | Behavior |
|---|---|
| GET /api/v1/articles | Eligible articles with combined category/tag/publisher/since filters, commit-watermark keyset paging, and a signed updates baseline |
| GET /api/v1/articles/{id} | Public article, publisher/categories/active tags/story ID, null image; nonpublic/missing rows return 404 |
| GET /api/v1/categories | Stable bounded reference pages in category sort order |
| GET /api/v1/tags | Active tags, kind and literal case-insensitive substring q filtering |
| GET /api/v1/tags/{slug} | Active public tag detail |
| GET /api/v1/publishers | Active publishers, including publishers without articles |
| GET /api/v1/publishers/{slug} | Active public publisher detail |

Lists default to 20 and accept at most 100 results. Queries reject unknown/repeated
keys. Since is an inclusive aware publication bound normalized to UTC. Unknown or
inactive article filters return 404; known empty filters return an empty page.
Malformed, expired, wrong-scope/generation, and future-watermark cursors return 400.
Successful envelopes and problem responses retain numeric statuses/request IDs.

[ADR 0005](adr/0005-phase-4-public-endpoints.md) records implementation details,
literal search policy, resource bounds, import-check alignment, and migration/
restore obligations. [ADR 0004](adr/0004-public-read-consistency.md) remains the
consistency contract. All public data uses Stage 4.2's scalar projections.

## Migration and write ownership

Apply migration **c430001** before using the updated models. The migration locks,
backfills only eligible rows in publication/ID order, initializes the transactional
counter, and provides a downgrade without deleting article content. Tests verify
the migration on populated data and compare full metadata after round trips.

Article saves assign their first public sequence inside the existing outer owning
transaction and advisory lock. URL/content duplicates, rollback, and metadata-only
changes allocate no committed arrival. Future approval/source-activation writers
must use services.arrivals.register_public_arrivals after flushing under that same
lock; it never commits. Eligibility and invalidation ownership are still service
responsibilities, not automatic ORM publication or GET-side repairs.

## Verification on disposable services

| Check | Result |
|---|---|
| Mandatory Python 3.12/PostgreSQL 16/Redis 7 suite | **599 passed**, including **216 integration tests**, no skips; **325.65 seconds** |
| New cases | 22 integration + 17 cursor/security unit cases |
| Final focused integration run | 22 passed in 31.46 seconds |
| All host database-free cases | 383 passed |
| Migration coverage | Eligible-only backfill, downgrade/upgrade, metadata comparison, historical migration regressions |
| Ordering proof | Independent PostgreSQL connections; a pre-reserved lower article ID receives the later arrival; a reader cannot observe uncommitted high watermarks |
| Traversal | 500 original rows exactly once across changing page sizes/timestamp ties, excluding both newer and backdated commits |
| Snapshots | Renames, inactive rows, literal wildcard search, reuse, capacity, expiry, reset/outage and HTTP retry behavior |
| Metadata versions | Commit/rollback/savepoints, ORM DML, no-op seeding, and dry-run rollback |
| Ruff / format | Passed; 159 Python files checked |
| Strict mypy | Passed on 85 application files |
| Import boundaries | All six contracts kept; direct API rule aligned with legitimate service-to-model imports |
| Bandit | Passed |
| Public contracts | OpenAPI and checked-in frontend types regenerated; cold/repeated factory contracts pass |
| Frontend | Lint, types, format, both tests, and production build pass |
| Dependency audits | Backend: no known vulnerabilities; local project is not on PyPI. Frontend: passes required high-severity threshold; one moderate advisory remains |
| Secret scans | Complete Git history (15 commits) and tracked/untracked change contents: no leaks found |

The 34 full-suite warnings are existing Flask-Migrate get_engine deprecations.
Tests never use development data or live publisher HTTP. New pagination, ordering,
migration, and metadata cases are required by the integration gate rather than
silently skippable. The host uses Python 3.14; acceptance runs use Python 3.12.

## Reproduce

From the repository root:

```powershell
./infra/scripts/test-backend.ps1
./infra/scripts/test-backend.ps1 -PytestArgs @('tests/integration/test_public_endpoints.py', 'tests/integration/test_public_arrivals.py', 'tests/integration/test_metadata_versions.py', '-q')
```

Contract generation remains `python export_openapi.py` from backend and
`pnpm --dir frontend types` from the root. Existing seed inputs remain insert-only;
the editorial review drafts are not activated.

## Remaining milestone work

Ranked story endpoints and polling consumption are Stages 4.5–4.6. The article
baseline is issued now, but no /updates endpoint is claimed. Response caching,
ETags/304/freshness handling, and distributed rate limiting/CORS restrictions are
Stages 4.7–4.9. Performance benchmarks on 100k articles and final hosted acceptance
remain Stages 4.10–4.11; the timings above are test durations, not HTTP p95 claims.
The Next.js site remains the API health shell until its later UI phase. Media,
search, admin, deployment, and production restore work are not part of this batch.
