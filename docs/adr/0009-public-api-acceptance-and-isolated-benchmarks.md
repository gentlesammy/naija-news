# ADR 0009: Public API acceptance and isolated benchmarks

Date: 2026-11-12. Status: accepted for local implementation; phase acceptance
still requires the hosted gates and owner sign-off.

## Context

Stages 4.10–4.11 need evidence for the delivered public API and the 100k-row
latency requirements. Existing service tests cannot establish HTTP performance
or prove that runtime responses satisfy the committed OpenAPI document.
Review also identified a snapshot retry that could repeat reads in the same
REPEATABLE READ transaction, associating old ordering with a new cache identity.

## Decision

Keep the Phase 3 mandatory gate and extend it with an explicit Phase 4 requirement
registry, including parameter variants. Missing services/cases and integration
skips/xfails fail the run. Persist requirement-to-test results alongside the
existing quality, cross-process and JUnit artifacts. Validate actual HTTP JSON
against the committed OpenAPI 3.0 schemas with a development-only pinned
validator; check bodyless HEAD/304 separately. Disallow remote schema retrieval.

Propagate snapshot version drift to the outer bounded response-cache attempt.
Its owning materializer ends the previous read transaction before trying again.
Do not retry inside the snapshot capture transaction. Snapshot navigation rejects
caller-owned transactions with 503/Retry-After 5, preserving their uncommitted
state; ordinary detail/chronological reads retain their no-store bypass.
Integration HTTP clients get separate application/session contexts, as real WSGI
requests do. Explicit caller-session tests opt out of that fixture behavior.

Use a separate, internally networked Compose project with no published ports or
development volumes for benchmarks. Require explicit disposable acknowledgement,
the exact lab database role/database/host and an empty schema before loading.
COPY deterministic synthetic rows in an owning transaction and maintain arrival
state and story aggregates. Finish VACUUM/ANALYZE before sampling. Never truncate
an existing dataset. Record the reference time and fixture distribution.

Run real Gunicorn HTTP requests with production cache/rate policies enabled.
Report warm, cold, filtered, continuation and conditional article reads, plus
quiet/recent/catch-up polling, independently at concurrency 1 and 4. Count actual
SQL statements so a supposed cache hit or miss cannot be silently mislabeled.
Record raw timings, nearest-rank p95, resource limits, versions, sample/warm-up
counts and SQLAlchemy-generated EXPLAIN (ANALYZE, BUFFERS) plans. Diagnostic
profiling requests run outside the timed sample sets. Timings exclude neither
HTTP connection setup nor reading the response body.

Diagnostic profiles run after each scenario's warm-up, with separate wall/CPU
timings and an explicit catch-up count plan. Startup imports and mapper setup are
not evidence for steady request cost. Response schemas are reused per application
and thread to reduce repeated field construction and garbage collection; payload
validation, public allowlists and final route serialization remain in place.

Keep deterministic correctness/query-count checks in regular CI and provide an
explicit performance workflow for a controlled runner. A timing failure produces
artifacts and a nonzero exit; it is not waived by the correctness suite. Hosted
execution is deferred by the owner in this checkout with no Git remote.

## Consequences

No production endpoint or test-only cache bypass is introduced. New validation
packages are development dependencies. The benchmark is a synthetic, immutable
read workload on a local Linux loopback connection; it is not evidence for TLS,
nginx, production hardware, ingestion contention or an arbitrary client history.
The lab uses real bound loopback peers to stay within enabled per-IP budgets;
forwarding headers remain untrusted. Phase 5 must wait for Phase 4 owner sign-off.

The handoff and verification reports retain failures and distinguish local
implementation, measured acceptance and hosted acceptance.

## SQL plan changes

The initial 100k-row filtered plan scanned the 200k category links and roughly
300k tag links in the filter direction. Existing association primary keys begin
with article ID. Reversible migration `c410001`, following `c430001`, adds
`(category_id, article_id)` and `(tag_id, article_id)` B-tree indexes. It changes
no editorial data or arrival state; downgrade removes just these indexes. Normal
CREATE INDEX takes a write-conflicting table lock: schedule migration before the
updated processes, with an appropriate maintenance window on populated installs.
Do not present these small-lab migration timings as a production lock budget.

The update count now applies the shared eligibility SELECT directly to COUNT,
eliminating a redundant articles self-join. It still observes state and count in
one PostgreSQL statement and preserves every eligibility condition. Post-change
plans and HTTP results are recorded in the verification report.
