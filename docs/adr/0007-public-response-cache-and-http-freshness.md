# ADR 0007: Public response caching and HTTP freshness

Date: 2026-11-10. Status: Implemented locally in Stages 4.7–4.8.
Supplements [ADR 0004](0004-public-read-consistency.md) and
[ADR 0006](0006-story-ranking-and-update-polling.md). Hosted CI remains deferred.

## Boundaries and representations

Domain facade services call services.public_cache.read_public with an explicit
endpoint policy. Routes still validate arguments, call one domain service, and
serialize their declared schema. Public schemas dump the scalar projections into
JSON-safe data; cached data is loaded through the same schema before final route
serialization. ORM instances, private model fields, exceptions, and session state
are never cached. A malformed or schema-invalid cached value is a miss.

core.response_cache owns only generic JSON storage, clocks, dependency identities,
and snapshot references. It imports no models, services, schemas, routes, or tasks.
The HTTP adapter in core.http_cache reads selected representation metadata after
Smorest serialization. Cache dependencies, schema selection, and SQL stay in
services; no business query runs in the HTTP adapter.

The application namespace hashes the database destination and signing key, without
including either value verbatim in Redis keys or logs. Variant identity includes
schema/protocol revision, endpoint, sort, normalized arguments, default limit, a
digest of the opaque cursor, and the five-second epoch for story representations.
UTC-equivalent since values normalize identically. Each Redis key also incorporates
read_versions(scopes).identity, including server, generation, and scope epochs.

## Dependencies and producers

| Representation | Dependencies |
|---|---|
| Article list | global, categories, tags, publishers; supplied category/tag/publisher scopes |
| Article detail | global, resolved story ID, categories, tags, publishers |
| Story list | global, categories, tags, publishers; supplied category/tag scopes |
| Story detail and coverage page | global, story ID, categories, tags, publishers |
| Category discovery | categories |
| Tag discovery/detail | tags |
| Publisher discovery/detail | publishers |
| Updates and health | No response cache or validator |

Article saves, duplicate metadata updates, retention, and automatic feed disable
already publish affected article/story scopes after their owning commit. Category,
tag, and publisher ORM flush/DML producers publish plural metadata scopes, including
seed changes. Savepoints and rollbacks retain their existing semantics. Alias-only
changes publish the internal dictionary scope; public fields contain no aliases
or matching rules, so public responses do not depend on tag_dictionary.

Future approval, activation, membership, and visibility writers retain the lock,
arrival, aggregate, and explicit invalidation contracts in ADRs 0002/0005. Core
table/raw SQL writers must register intent themselves. No GET invents missing
write-side invalidations. The hard lifetime bounds stale data when publication
fails; it does not provide immediate invalidation for an unsupported raw writer.
Broad global dependencies on news reads are intentional; metadata reads retain
their validators across unrelated article/publisher changes.

## Fill consistency, session ownership, and failure

Read the dependency identity before cache access and verify it after a hit or
database materialization. A changed identity discards that attempt; retry once.
Continued churn produces a fresh uncached database response with no reusable ETag.
A late SET writes only the original identity's key, never a newer identity's key.
Cache fill uses a fresh read transaction on every attempt, so a retry cannot stamp
an older repeatable-read snapshot with a newly observed dependency identity.

Shared reads require a clean owning session without an existing transaction or
pending ORM changes. A caller with an active transaction bypasses shared caching
and validators. Only transactions opened by this clean read path can be ended
before a new materialization; caller-owned writer state is never rolled back.
Read operations never commit, allocate arrivals, invalidate scopes, or dispatch
refresh work.

JSON envelopes record the original generation time, fixed absolute expiry, variant,
identity, public payload, and navigation snapshot references, with an integrity
checksum. Each encoded entry is bounded to 4 MiB. Redis TTL is cleanup; explicit
timestamp validation also rejects expired values, backward-clock/future values,
and lifetimes over sixty seconds. Hits never SET or renew a value. Failed GET,
SET, version reads, decoding, or corrupt values cannot fabricate data; database
fallback is no-store when Redis availability is uncertain. Oversized results are
served uncached. Existing snapshot overload and outage behavior remains distinct:
navigation may still require a 503 even when a response-cache fallback is possible.

Cursor authentication, endpoint/filter binding, expiry, and required database
generation/watermark checks run before cached page reuse. Snapshot pages also
verify live navigation state. Stored snapshot references cap response expiry;
a lost first-page snapshot causes a miss and recapture, while an invalid
continuation returns 400. This preserves ADR 0006's fixed navigation lifetime.

## HTTP protocol

Successful eligible news reads use weak ETags over canonical public JSON, variant,
and dependency identity. Conditional GET and HEAD use weak comparison, including
strong-form equivalents, validator lists, and wildcard matching. A match returns
304 with no body or entity content headers. This is the documented exception to
JSON envelopes; health, updates, and errors never become 304.

Normal responses use public, max-age=60, must-revalidate. Age is rounded upward
from the original materialization time, never reset on a cache hit or 304. Expires
retains the fixed absolute deadline. The HTTP response Date reflects response
time, while Age carries the original data age. A representation already 59 seconds
old therefore has at most one second of downstream freshness left.

Story responses expire at the next five-second evaluation boundary. Navigation
and cursor deadlines may also shorten freshness. For these responses, max-age is
rounded down to their bounded lifetime, at most sixty seconds. If no whole second
remains, respond no-store without an ETag. After expiry, query current data before
considering a 304, even if invalidation publication was lost. A newly checked,
unchanged representation may retain its content validator; an unchecked stale
body can never renew itself through repeated conditional requests.

All API problem responses, health probes, polling, and uncertain cache reads use
no-store. Vary includes Origin for selected public reads; request IDs and CORS
headers survive 304. Conditional-request preflight allows If-None-Match and the
public CORS header list exposes Age and freshness headers. Origin restrictions,
proxy trust, and distributed rate limits remain the separate Stage 4.9 work.

No dependency, environment variable, or migration is added. Existing c430001
remains required. See [verification](../phase-4-stages-4.7-4.8.md).
