# ADR 0006: Ranked stories and update polling

Date: 2026-11-10. Status: Implemented locally in Stages 4.5–4.6.
Supplements [ADR 0004](0004-public-read-consistency.md) and
[ADR 0005](0005-phase-4-public-endpoints.md). Hosted acceptance remains deferred.

## Story matching and ranking

GET /api/v1/stories accepts category, tag, cursor, and limit. A category or tag
matches any eligible member, rather than only the stored primary category. When
both are supplied, the same eligible article must carry both. Unknown categories
and missing/inactive tags return 404. Counts and ranking include all eligible
members of a matching story, not only its matching subset.

SQL groups eligible members by story and calculates distinct publisher count and
latest publication time. The score is publisher_count ** 0.8 times six-hour
half-life decay, evaluated at the UTC time rounded down to a five-second boundary.
Age is clamped at zero. Numeric decay and a zero branch at 1075 half-lives avoid
PostgreSQL floating-point underflow for ancient timestamps. Ordering is score,
latest eligible publication, and story ID, all descending. Persisted write-time
scores do not determine this ordering.

The immutable snapshot contains score strings and story IDs in SQL order. Its
score values and order stay frozen for the traversal. Current public eligibility,
filters, leads, publisher counts, and up to three distinct other outlets are
re-read on each page. An ineligible story is skipped; later eligible positions
fill the page. New coverage can therefore change a returned count without
changing that traversal's score or order. Start a new first page to see new ranks.

The reference and story services share streaming snapshot capture and bound-array
WITH ORDINALITY selection in services/public_snapshots.py. The core store remains
model-free. Capture verifies committed dependency identities before and after SQL,
retries once, and fails with retryable 503 on continued churn. Story dependencies
are global, categories, tags, and publishers. Reuse also includes endpoint/filter
binding and the five-second evaluation epoch.

ADR 0004's bounds remain unchanged: 60-second fixed expiry, 100,000 items and 8 MiB
per snapshot, 128 live snapshots and 64 MiB total payload. Admission never evicts a
live traversal. Redis accounting uses HSTRLEN rather than copying every payload
while totaling bytes; its hash format and atomic admission policy are unchanged.
Lost, corrupt, expired, or mismatched continuations return 400 invalid_cursor;
unavailable first-page admission returns 503 with Retry-After: 5.

## Coverage detail

GET /api/v1/stories/{id} accepts only limit and cursor. It returns the current
public story plus a bounded articles collection. Coverage reuses chronological
article paging with the story ID in the signed endpoint identity, a committed
arrival watermark, and a fixed fifteen-minute traversal lifetime. Article-list,
rank-list, and other-story cursors are not interchangeable. A valid locked manual
lead is preserved; an ineligible lead falls back without changing the database.
Missing stories and stories with no eligible members return 404. Detail coverage
requires PostgreSQL but does not depend on Redis snapshots.

## Polling

GET /api/v1/updates requires since. Clients use meta.updates_version from an
article page or the reserved literal initial. Initial returns a current baseline
with zero new_count. Subsequent polls return the current version and count of
currently eligible surviving rows whose first-public sequence is above the supplied
boundary and at or below the observed committed counter. Polling is global; no
category, tag, or publisher filters are accepted.

The existing c430001 state and transactional arrivals are reused. No migration or
new counter is introduced. Backdated first publications count; metadata edits,
duplicates, retention, rollback, and re-enabling previously public rows allocate
no arrival. First approval of a previously unpublished row counts. Future approval
and activation writers retain ADR 0005's lock, flush, allocation, and invalidation
obligations. GET requests never allocate arrivals or repair aggregates.

The decoder authenticates the separately signed naijanews.updates.v1 payload
before parsing, rejects duplicate/unknown JSON members, validates exact scalar
types and canonical generation identity, and checks its 24-hour expiry. Malformed,
expired, wrong-generation, and future-sequence versions return 400
invalid_update_version with explicit since=initial restart instructions. Missing,
empty, oversized, repeated, and unknown query arguments return 422.

One PostgreSQL statement selects the state CTE and eligible range count using the
same MVCC statement snapshot. A commit after that observation remains above the
returned boundary and is included by the next poll. Redis counters, resets, and
outages cannot fabricate a zero count. All polling responses, including errors,
carry Cache-Control: no-store. Database state absence returns 503.

## Consequences and remaining work

Routes remain thin Smorest blueprints with Marshmallow validation and responses;
all SQL remains in services. No new dependencies, configuration, or business-table
GET mutations are introduced. The documented decorator typing override extends to
the two new blueprints; service/function bodies retain strict checking.

These snapshots are navigation state. Response caching, ETags, conditional GET,
and distributed rate limits remain Stages 4.7–4.9. Stage 4.10 must measure HTTP p95
on its documented workload; correctness tests are not latency evidence. See
[batch verification](../phase-4-stages-4.5-4.6.md).
