# ADR 0005: Article and discovery implementation contracts

Date: 2026-11-10. Status: Implemented and verified locally in Stages 4.3–4.4.
Hosted CI and final phase acceptance remain deferred. Supplements ADR 0004.

## Public endpoints

Articles, categories, tags, and publishers now have their planned public read
routes. Each route validates path/query schemas, calls one domain service, and
serializes a declared envelope. Detail routes also reject unknown query keys.
Their 400/404/422/503 responses are documented as problem+json; snapshot admission
failures include Retry-After 5. Media remains null and source/editorial fields stay
excluded. Stories and update polling endpoints remain assigned to the next batch.

Tag `q` matching is a case-insensitive **literal substring** of the public name.
Backslash, percent, and underscore are escaped before bound ILIKE matching. Names
are ordered by lower(name) COLLATE C, slug COLLATE C, and ID. Categories use their
sort order, slug, and ID. No regular expression or full-text query is evaluated.

## Transactional arrivals and cursor versions

Migration c430001 adds the singleton public_read_state and nullable, unique indexed
article public_arrival_seq. It acquires the existing advisory lock before the
backfill and uses ADR 0002 eligibility, including matching feed/publisher ownership.
The transaction initializes the counter from the deterministic backfill. The new
model is registered with Flask-Migrate and has a working downgrade.

The existing save service calls register_public_arrivals inside its locked save
transaction after article/classification flush and before aggregate/refresh work.
The helper never commits. Its transactional counter update precedes assignment;
rollback restores both. First-public approvals/source activations must flush their
changes and call the same helper while holding the assignment lock acquired before
row changes. Current automatic disable only removes eligibility and allocates none.
Future admin activation/approval services must also repair aggregates and register
their existing invalidation intents; the allocation helper is not an admin endpoint.
Raw SQL/Core writers must follow these explicit service contracts.

News endpoints exclusively accept cursor v2 with signed endpoint/filter/order,
position, expiry, generation, and watermark/snapshot identity. Prototype v1 remains
available internally for its existing tests but is rejected by these endpoints.
Article traversal expiry is fixed at fifteen minutes from its first page. The
updates_version metadata uses the separately domain-signed, 24-hour polling
baseline defined by ADR 0004; the polling consumer is Stage 4.6.

## Reference snapshots

The generic core snapshot store has no model/service imports. One Redis hash holds
payloads, their admission metadata, and reuse indexes in a single eviction unit.
An atomic Lua operation reaps expired entries, reuses a matching live snapshot, and
checks admission. HKEYS inspects this bounded hash, never the Redis keyspace.
Whole-key eviction cannot leave payload keys alive after losing their accounting.

Limits remain those in ADR 0004: 100,000 positions, 8 MiB per encoded snapshot,
128 live snapshots, and 64 MiB total payload. SQL capture streams in batches of
500 and checks encoded size while building positions. Overload returns 503, not a
silently truncated set. Payloads store only IDs and sort keys, never article text
or media URLs. Payload creation/expiry are explicit; sixty-second expiry is never
extended by continuation. The hash's 120-second idle TTL is cleanup only.

A continuation authenticates before SQL, verifies that its frozen key belongs to
the bound snapshot, then uses a bound PostgreSQL array WITH ORDINALITY to fill the
page from currently eligible rows. Deletes, activation changes, and literal filter
changes cannot create empty has-more loops. Renaming a resource does not move its
frozen position. Missing/corrupt/expired snapshots require restart with HTTP 400;
unavailable first-page snapshot admission returns 503 with Retry-After 5.

Reuse includes endpoint/filter binding, committed metadata dependency identity, and
a five-second capture epoch. Capture checks versions before and after SQL and
retries at most once; sustained churn returns a retryable 503. This is snapshot
storage, not the response cache assigned to Stage 4.7.

## Metadata publication and import checks

Categories, tags, and publishers have plural metadata scopes. App-owned ORM flush
and ORM-DML listeners register intent through invalidate_after_commit; successful
savepoints merge and rollback discards it. No-op seed runs publish nothing and dry
runs roll back intent. Tag/alias dictionary publication retains its existing key.
Core table/raw SQL writes require explicit intent registration.

These plural scopes are cache-only and excluded from the current frontend refresh
tag transport, as is the existing tag-dictionary scope. They do not reinterpret
global invalidation counts as arrivals. ADR 0004's future response-cache consumers
must include the plural scopes for embedded metadata. Phase 7 must explicitly wire
metadata page revalidation when its receiver/pages exist; this stage does not claim
that frontend behavior. The sender remains disabled by default.

The API import contract now checks direct imports, matching AGENTS.md: a route may
import a service that queries models. Direct API imports of models/ingestion/tasks
remain forbidden; all other five import contracts retain their transitive checks.
The documented untyped Smorest-decorator mypy override is extended only to the four
new blueprint modules; their function bodies remain strictly typed.

## Migration and recovery operations

Drain old API/ingestion workers before applying c430001, then start the matching
application version. Existing eligible articles receive baseline sequences without
reclassification or reclustering; held/inactive-source rows remain unassigned.
Apply through the existing migration service or `flask --app wsgi db upgrade`.
Downgrade only with the new endpoints/writers stopped; it removes read-state fields
and invalidates their client protocol, preserving article content and associations.

Restore the whole database consistently, including public_read_state. With traffic
and writers drained, rotate its generation UUID before reopening. Preserve the
restored counter rather than recomputing it from surviving article IDs or Redis.
Allow at least sixty seconds after draining for all previous Redis snapshots to
expire before serving restored data. Old article cursors fail their generation
check, and old reference cursors fail their snapshot expiry check. These are
operational requirements; no production restore or deployment was performed here.

See [verification](../phase-4-stages-4.3-4.4.md) for actual executed evidence.
