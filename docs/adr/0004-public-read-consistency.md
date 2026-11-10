# ADR 0004: Public read consistency and Phase 4 contracts

Date: 2026-11-09

Status: Selected for local Phase 4 implementation. Hosted CI is explicitly deferred
by the owner; this record does not claim hosted acceptance or phase sign-off.

Scope: Stage 4.0. Supplements ADRs 0002 and 0003. Query/storage work is assigned
below to later stages; it is not implemented by this decision record.

## 1. Inputs, fields, and visibility

Retain ADR 0003's public field allowlists, null images, default limit 20, maximum
100, strict IDs/slugs, literal tag search, and rejection of unknown/repeated keys.
`since` on article lists is an inclusive publication-time lower bound, normalized
to UTC. Category, tag, publisher, and since filters are combined with AND. Missing
or inactive filter resources return 404; existing filters with no matches return
an empty 200 page. Unknown/invalid values are never silently ignored.

Use the existing ADR 0002 eligibility predicate everywhere: visible article,
`duplicate_of_id IS NULL`, active feed, active publisher. No extra age or feed
approval predicate is introduced in this phase: ingestion already requires approved
sources, and changing eligibility requires aligned aggregate writers. Retention
removes old rows; read queries do not add a separate rolling cutoff. Future approval
revocation must deactivate the feed through the existing writer protocol.

Inactive tags never appear in nested output or tag filters. Article detail and story
coverage apply the same eligibility. Zero-eligible-member stories return no list
row and 404 on detail. Counts, leads, and other outlets use eligible members only.
Publisher discovery includes every active publisher, even with no current articles;
categories include all configured categories; tags include active tags.

Stage 4.2 bounds projection inputs to 100 IDs and each article's public category/tag
collection to 100 associations. A 101st public association produces 503 rather than
silent truncation. Windowed association queries read at most 101 rows per article.
These are output/resource guards, not limits on stored editorial assignments.

Lists use `meta: {next_cursor, has_more}`. Article lists additionally require
`meta.updates_version`, captured with their traversal boundary, including empty
pages. Ordinary details and `/updates` use `{}` metadata. Story detail's metadata
describes its article-member page. No total counts are added.

## 2. Commit-ordered article arrivals (Stage 4.3, reused by 4.6)

Add a singleton `public_read_state` row with an immutable random generation UUID
and `last_arrival_seq BIGINT NOT NULL DEFAULT 0 CHECK >= 0`. Add nullable unique
`articles.public_arrival_seq BIGINT CHECK > 0`, with a PostgreSQL B-tree index.
Use the existing assignment advisory lock before any writer row locks and retain
READ COMMITTED. When an article becomes publicly eligible for the first time,
transactionally increment the singleton counter and assign its returned value to
the article. **Do not use a PostgreSQL sequence, article ID, fetched timestamp, or
Redis counter as a commit-order watermark.**

The same owning transaction commits article, counter, aggregate, and invalidation
intent. A rollback restores the counter and article; helpers only flush. Every
future eligibility writer, including approval, must use the same lock and helper.
Existing held articles receive an arrival sequence on their first publication.
Previously public articles retain their sequence through hide/re-enable cycles:
reenabling is not a new headline. URL metadata merges and retention allocate none.

The migration holds the assignment lock, backfills existing eligible articles in
`(published_at, id)` order, and initializes the counter above the backfill. Held or
inactive articles remain NULL. Deploy the writer helper with this migration before
serving read endpoints. Existing old application writers must be drained during
this upgrade. Downgrade removes the new index/column/table without modifying news
content. Restarting Redis never resets this state. A database restore must rotate
the generation before serving traffic, invalidating old continuation/update tokens.

No separate arrival ledger is required: indexed article sequence values and current
eligibility provide the defined count, while deleted articles intentionally stop
contributing. This avoids introducing a second retention lifecycle for an event log.

### Ordering proof and mandatory tests

If writer A allocates N while holding the transaction lock, writer B cannot allocate
N+1 until A commits or rolls back. A reader sees the previously committed counter
until A commits; B cannot publish a higher watermark first. Rollback permits reuse
of N. An article ID reserved before A starts has no bearing on this protocol.

Stage 4.3 must prove this with independent connections, a deliberately delayed
first writer, a second writer waiting on the lock, and a concurrent reader. Test
rollback, first publication, re-enabling, duplicate merges, and migration backfill.
This proof describes the design; the current Stage 4.0 deduplication regression is
not evidence that this future sequence mechanism has already been implemented.

## 3. Article and member pagination (Stage 4.3)

First page captures the committed generation and high watermark W. Select eligible
rows with `public_arrival_seq <= W`, apply filters, order by
`(published_at DESC, id DESC)`, and fetch `limit + 1`. Subsequent pages keep W and
use the strict tuple `< (last_published_at, last_id)` boundary. Publication time
and ID are immutable for this traversal contract; any future publication-time
correction must invalidate the generation before changing ordering keys.

The cursor expires 15 minutes after the first page; continuations never extend it.
Live eligibility and filter membership are rechecked on every page. Removal or
hiding may omit an originally eligible row; this is intentional. No stale snapshot
can restore it. Newly committed or first-approved articles have sequence > W and
are excluded even when backdated. Metadata/visibility edits may change matching
rows; the no-gaps acceptance case holds the original rows' visibility/filter data
constant and adds new rows concurrently. Previously public, re-enabled rows can
reappear only if they lie after the current tuple; they are not counted as arrivals.

Stage 4.3 extends the internal codec to **v2 before exposing news endpoints**, adding
signed `watermark` and `generation` fields to ADR 0003's payload. `watermark` is a
nonnegative signed-64-bit integer; `generation` is 32 lowercase hexadecimal UUID
characters. These fields are mandatory for `published_desc`; snapshot sorts use
null for both. Preserve the `(published_at, id)` position, endpoint/filter binding,
4096-byte token bound, exact JSON keys, and UTC validation. Use HMAC domain prefix
`naijanews.cursor.v2.`; reject v1 on these future endpoints. No live news clients
exist yet. Query syntax validation stays in schemas; services verify the token
before SQL, then compare its generation with the database state. Bad, expired,
wrong-generation, or future-watermark cursors return 400 `invalid_cursor`.

For 500 initial eligible rows, inserts with both newer and older publication dates
must produce zero duplicates and no omissions from the original set. Test equal
timestamps and variable page sizes too. Index needs: descending publication/ID
index, arrival-sequence index, and existing indexed association filters using
EXISTS. Confirm actual plans and p95 on 100k articles; add composite indexes only
where EXPLAIN evidence justifies them.

## 4. Ranked stories and reference pagination (Stages 4.4–4.5)

Use bounded immutable Redis snapshots of ordered IDs and sort keys. Store story
scores as evaluated at `floor(now / 5 seconds) * 5 seconds`; order by score DESC,
last_updated_at DESC, ID DESC. Freeze ordering and score values for the traversal,
not just the clock. Re-read eligible leads, counts, member data, and outlets for
each response. New stories and changes in rank appear on a new first-page request.
No snapshot stores serialized article text or origin media URLs.

Reference ordering is `(sort_order, slug, id)` ASC for categories and
`(lower(name) COLLATE "C", slug COLLATE "C", id)` ASC for tags/publishers. Freeze
these ordered IDs too, so name edits cannot move the same row across pages.
Return current public metadata, and exclude newly inactive/deleted resources.
For a continuing snapshot, a skipped ineligible item advances the consumed
position. Fetch enough later eligible items to fill the requested page and derive
`has_more` from remaining eligible membership, rather than returning empty-page
loops. The total scan is bounded by the snapshot's item limit.

Snapshot cursor policies use ADR 0003's `snapshot_id`; story cursors carry the
last consumed positive ordinal, references carry their frozen key tuple. The
store verifies the tuple/ordinal belongs to that snapshot. IDs are random UUIDs.
Expiry is **60 seconds from capture**, never extended, and no continuation uses
a newly ranked replacement snapshot. Missing, expired, or mismatched snapshots
return 400 `invalid_cursor` with restart instructions. Live story coverage pages
use chronological article watermarks and the story ID in the endpoint binding.
All coverage remains accessible through bounded pages; it is never truncated.

### Storage and overload policy

Hard bounds: 100,000 items and 8 MiB encoded payload per snapshot, 128 live snapshots
and 64 MiB total encoded snapshot payload across the application. Store explicit
created/expiry times and validate them even if Redis TTL is misconfigured. Atomic
Lua admission checks count/bytes and removes expired registry entries (at most 128
entries). Reuse a snapshot for the same normalized filters, dependency identity,
and evaluation epoch. Never evict a still-valid snapshot just to admit a new one.
Oversized result sets or exhausted admission return 503 `service_unavailable`,
`Retry-After: 5`; never claim a truncated set is complete. Defaults and hard bounds
are resource/security limits, reviewed with the ADR; future operational tuning must
remain inside those bounds and retain acceptance tests.

Redis loss disables snapshot creation/retrieval: first pages requiring a snapshot
return 503; a continuation whose snapshot was lost returns 400 and requires restart.
Article/member keyset paging remains database-backed. Snapshot writes are cache
operations, never commits or mutations of business tables from a GET request.

## 5. Updates protocol (Stage 4.6)

`new_count` means currently public articles whose **first** public arrival sequence
is greater than the client's observed watermark and no greater than the current
committed watermark. Count rows, not the difference between counters. A deleted,
held, hidden, or inactive-source article does not contribute. Changes to metadata,
re-enabling previously public rows, and retention create no arrival. First approval
of a previously held/unpublished row does count. Polling is global, without filters.

Clients normally use the `meta.updates_version` returned by an article page. It
encodes that page's W, not a later response-time counter. Alternatively,
`GET /updates?since=initial` returns a current baseline and `new_count: 0`.
The reserved literal `initial` is the only unsigned bootstrap value; omission is
422. A successful poll always returns a new version for the current high watermark,
even when no currently eligible new article remains.

Version payload: exactly `{v: 1, generation, sequence, expires}`, signed with the
existing SECRET_KEY using domain prefix `naijanews.updates.v1.` and the same bounded
base64url/HMAC syntax as cursors. Lifetime is 24 hours from token issuance.
Invalid, expired, wrong-generation, or future-sequence versions return 400
`invalid_update_version` and instructions to restart with `since=initial`. They
never silently return zero or treat missing Redis counters as valid history.

Read state and count within one SQL statement snapshot (a state CTE plus indexed
eligible count). A commit after that statement is visible on the next poll, not
lost. Redis is not the count source. `/updates` bypasses response caching and uses
`Cache-Control: no-store`; test its <20 ms p95 gate on the required dataset.
Required cases include delayed/out-of-order attempted writers, rollback, duplicate
metadata edits, approvals, hide/reenable, retention, resets, and zero-count polls.

## 6. Cache and HTTP coherence (Stages 4.7–4.8)

Use `read_versions(scopes).identity`, never integer counter differences. Cache keys
include API version, endpoint, canonical validated filters, limit, cursor digest,
dependency identity, and story evaluation epoch where applicable. Include an
explicit namespace/schema revision when a representation changes.

| Representation | Required scope dependencies |
|---|---|
| Article lists | global, categories, tags, publishers; applicable category/tag/publisher scopes |
| Article detail | global, story ID, categories, tags, publishers |
| Story list/detail | global, categories, tags, publishers; applicable filter/story scopes |
| Category/tag/publisher discovery/detail | the matching plural metadata scope |
| Updates | database state and eligibility; no response cache |

Introduce the plural metadata scopes with metadata writers in Stage 4.4/4.7;
ingestion hooks alone are insufficient. Seed, future admin, and maintenance paths
must register affected metadata and existing article/story scopes through
`invalidate_after_commit` in their owning transaction. Alias-only changes still
publish the existing tag-dictionary scope; public tag mutations publish `tags` too.
No version bump or revalidation before commit. Test changes, deletion, rollback,
and no-op seed runs explicitly.

Read dependency identities before and after database materialization. If changed,
retry once; if changing again, return an uncached fresh database response with
`no-store`, and do not issue a reusable ETag for that response. On Redis version/cache
failure, bypass the response cache. Snapshot admission and the rate limiter are
separate availability dependencies with the failure behavior specified here.

Cache entries carry original materialization time; reject ages >=60 seconds.
Return max-age=60 and Age measured from the original timestamp, giving downstream
remaining freshness of 60 minus Age. Never renew the window on a cache hit. No stale-while-revalidate extension.
For time-varying story data, cache/validator expiry is also capped at the next
five-second evaluation epoch and snapshot expiry. Content ETags hash canonical
public JSON plus its dependency/evaluation identity. Recheck freshness and current
identity before answering If-None-Match; 304 cannot extend original data age.
Current eligible content is always re-queried after a relevant published change.

## 7. Public rate and CORS policy (Stage 4.9)

Shared Redis fixed-window limit: 120 requests per minute per client IP across public
news endpoints. Invalid requests count too. Health probes, OpenAPI/docs, and OPTIONS
preflight are exempt. Exceeded quota returns 429 problem+json and numeric
Retry-After to the end of the window. Redis limiter failure returns 503 with
Retry-After 5; never silently fall back to independent per-worker quotas.

Use the socket peer address. Ignore forwarded client-address headers in the current
direct-access stack; do not install unconditional ProxyFix. Later nginx deployment
must restrict direct backend access and overwrite trusted headers before explicitly
configuring exactly one trusted hop. Origins remain exact allowlisted matches;
only public GET/HEAD/OPTIONS use public CORS, without credentials. Preserve probe
behavior; never apply this policy to future admin session routes.

## 8. Delivery map and acceptance

- Stage 4.0 implements the dedup race correction, portable fixture attributes,
  required regression gate, and these decisions. It introduces no DB migration.
- Stage 4.2 implements shared eligible projections.
- Stage 4.3 ships the state/arrival migration, writer integration/backfill, v2
  chronological codec, article endpoints, and article-page update baseline metadata.
- Stage 4.4 adds reference queries/snapshots and metadata writer registration;
  Stage 4.5 adds story ranking snapshots/member paging using the same bounded store.
- Stage 4.6 implements signed update versions/counting over Stage 4.3 state.
- Stages 4.7–4.9 implement cache consumers, HTTP validators, and security policy.
- Stages 4.10–4.11 run full acceptance/performance gates and obtain phase acceptance.

Downgrades and metadata/arrival writer coverage are required in the stages that
introduce those mechanisms. Do not implement planned protocols as partial shortcuts
in routes or describe them as already verified. Concrete endpoint examples and
scenario acceptance cases are in [the Stage 4.0 contract report](../phase-4-read-contracts.md).
