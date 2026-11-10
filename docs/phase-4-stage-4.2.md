# Stage 4.2: Shared public eligibility and projections

Date: 2026-11-10.

## Implementation

`services/public_eligibility.py` owns the SQL predicate shared by public reads and
`stories.eligible_member_ids`: visible, nonduplicate articles, active feed/publisher,
and a matching feed/publisher relationship. Category/tag filters use correlated
EXISTS queries, with active-tag checks, and optional publisher/publication bounds.
No additional age/approval filter changes ADR 0002's aggregate semantics.

`services/public_queries.py` returns immutable typed scalar views for categories,
tags, publishers, articles, and stories. No ORM entities or lazy relationships
escape to Marshmallow. Article inputs are bounded to 100 IDs, association rows to
101 per article (the 101st produces an explicit 503), and other outlet previews to
three distinct publishers. Requested ID order is retained and duplicates collapse.
Inactive tags are excluded before association ranking. Images remain null.

Story projections aggregate eligible members in SQL instead of trusting stale
stored public counts or score. They preserve a valid locked lead and otherwise use
the aggregate writer's image/summary/publication/ID priority. Ineligible locked
leads fall back in the response without modifying the stored cluster. Decay is
evaluated at the caller's aware reference time. Empty public stories and missing or
nonpublic details return NotFound. Active publisher/tag details use scalar views.

All execution uses no_autoflush and performs no commit, mutation, ingestion, or
repair. Dirty caller state remains pending; reads use database values. Article
batches use three SQL statements, story batches five, and serialization uses zero.
SQL computes full aggregate counts while returning bounded projection rows.

No routes, migrations, dependencies, or generated API contract changes are part of
this stage. Chronological paging, snapshots, updates, and HTTP caching remain in
their assigned stages. ADR 0004 documents the association resource bounds.

## Verification

- Focused real PostgreSQL/Redis run: **47 passed**, including projections,
  aggregate writers, and Stage 4.0 content-deduplication regressions.
- Projection cases cover held/hidden/duplicate articles, inactive feeds/publishers,
  mismatched source ownership, inactive tags, filters, stale aggregates, locked lead
  fallback, bounded outlets/metadata, read-only dirty sessions, and constant queries.
- Mandatory full regression: **560 passed**, including **194 integration tests**, no skips; 306.15 seconds on Python 3.12 with disposable PostgreSQL 16/Redis 7. The 24 warnings are existing migration API deprecations.
- Ruff lint/format: passed, 144 files checked.
- Strict mypy: passed, 74 application files.
- Import Linter: all six contracts kept. Bandit: passed.
- Frontend lint/typecheck/format, both tests, and production build: passed.
- Backend dependency audit: no known vulnerabilities (local package excluded from PyPI).
- Frontend audit: passes the high-severity threshold; one moderate advisory remains.
- Generated OpenAPI/types are unchanged; documentation links and whitespace pass.

The required integration gate now includes this projection module and its
no-autoflush/constant-query case. All database runs use the standalone disposable
test stack, never development data. Hosted CI and D18 activation remain explicitly
deferred by the owner; this report does not grant phase acceptance.

## Runner reliability

The initial full run had 559 passes and one worker-readiness timeout, matching the
historical Windows bind-mount startup issue. The process fixture now gives both
spawned workers one shared 90-second startup allowance and reports their PIDs/exit
codes on failure. Its ten-second debounce, 90-second task-delivery deadline,
one-message/one-request assertions, signature checks, and committed-row checks are
unchanged. The isolated gate passed in 37.24 seconds after the adjustment. The final
full suite passed all 560 tests with the mandatory gates enabled.
