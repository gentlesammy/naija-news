# ADR 0010: Search contracts and bounded ranked navigation

Date: 2026-11-13. Status: selected for local implementation in Stage 5.0;
runtime implementation begins in Stage 5.1. Phase acceptance remains pending.

Current checkpoint (2026-11-14): Stages 5.1–5.9 implement these decisions locally;
the original Stage 5.0 context below records the authorization at that time.
[Stage 5.10 handoff](../phase-5-handoff.md) describes the current consumer/operator
contract and acceptance ledger. Local correctness passed; measured performance
failed, hosted CI remains deferred and owner phase sign-off is pending. This
documentation stage adds no new architectural decision or acceptance waiver.

## Context and authorization

Phase 5 adds PostgreSQL search to the Flask public API. The owner requested
implementation of Stage 5.0 after reviewing the staged plan. That authorizes the
baseline and contract decisions here; it does not signify Phase 4 acceptance or
authorization to implement later stages. Hosted CI remains owner-deferred and
there is no Git remote. See the [Stage 5.0 report](../phase-5-stage-5.0.md).

The following choices settle the decisions in milestone5_plan.md for dependent
implementation. They extend the architecture's existing search design. They do
not change currently deployed API behavior, quotas, models or generated contracts.

## Inputs and matching

`GET /api/v1/search` accepts exactly `q`, `category`, `publisher`, `cursor`, and
`limit`. Required `q` is Unicode NFC-normalized and trimmed at its ends, then
measured in Unicode code points: 2–200 inclusive. Reject embedded NUL and other
control characters except whitespace (tab, CR and LF); map permitted whitespace
to ASCII spaces before parsing. Preserve internal space runs, quotes, hyphens,
case and operator spelling; do not strip punctuation with clustering helpers.
Enforce at most 4096 UTF-8 bytes after folding; expansion beyond that is a query
error. Unknown and repeated keys are rejected, including repeated `q`.

Use one versioned SQL folding function, `public.search_fold_v1(text)`, on both
documents and query text. It performs NFKD normalization, removes combining marks
in U+0300–U+036F, then applies the explicitly qualified installed `unaccent`
dictionary. This intentionally removes Latin accent marks, including the stacked
marks in `Ọ̀yọ́`, and compatibility variants; it is not universal transliteration.
The `simple` text configuration handles lexeme case normalization without English
stemming. Keep web-search punctuation intact through folding. Cursor/cache query
identity is a digest of folded query text plus normalization version, not a
punctuation-stripped approximation or raw user text in Redis key names/logs.

Parse with bound `websearch_to_tsquery('pg_catalog.simple', folded_q)`. Accept its
documented tolerant syntax: adjacent terms, quoted phrases, `OR`, and `-term`
exclusions; unmatched quotes follow PostgreSQL's tolerant parsing. Do not expose
raw tsquery operators or implement a custom expression evaluator. Reject queries
with zero nodes or an empty/`T` indexable query tree (for example punctuation-only,
exclusion-only, or an OR branch making the query unbounded). Check with `numnode`
and `querytree` before candidate scans; do not string-parse user query syntax.
This avoids treating a negative-only search as a request for the whole corpus.

Store an article vector generated from folded title weight A concatenated with
folded `coalesce(summary, '')` weight B, retaining lexeme positions. Match with
`@@` against that vector. Phrase semantics follow concatenated PostgreSQL vectors,
including possible adjacency across the title/summary boundary. No full bodies,
HTML highlights, article fuzzy fallback, stemming or automatic query rewriting.

Category and publisher slugs combine with AND before ranking. Reuse existing
public eligibility: visible, nonduplicate articles with active publisher/feed
and consistent ownership, including nested projection rules. Do not add approval
or age filters absent from the shared Phase 4 policy. Missing category or missing/
inactive publisher is 404 `not_found`; known filters with no matches yield empty
200. Search GETs do not commit, autoflush writes, ingest or repair anything.

## Validation and errors

The limiter runs before validation; a quota or limiter outage can therefore mask
an invalid argument. After it, use this deterministic precedence:

1. Unknown/repeated keys, invalid limit/slug syntax: 422 `validation_failed`.
2. Missing/blank/out-of-length/control input `q`: 400
   `invalid_search_query` (`invalid_publisher_query` in publisher query mode).
3. Cursor syntax/signature/endpoint/query/filter binding/expiry: 400
   `invalid_cursor`.
4. Semantic unbounded/empty tsquery: 400 `invalid_search_query`.
5. Filter existence and current navigation state checks, then candidate reads.

Stage 5.2 makes the database boundary explicit: schemas check cursor syntax
after input text, without SQL. Stage 5.3 checks SQL-folded emptiness/4096-byte
size before cursor signature/binding verification and semantic query checks.
Thus malformed cursor syntax wins over a folded-size error requiring SQL;
input text errors still win over malformed cursor syntax. No Python unaccent
approximation is used to predict dictionary expansion. Folded query identities
are shared by navigation and response variants and include `search_fold_v1`;
endpoint, filters and rank version are bound separately. Publisher mode uses
its exact lowercase/C-collation folded expression before hashing.

`limit` defaults to 20 and must be 1–100; it is rejected rather than clamped.
Cursor position types, maximum token length and HMAC verification reuse the
existing codec. Use central RFC 9457 handlers, numeric status, request ID and
no-store problems. Preserve 422 on existing public query schemas. Never expose
SQL, vectors, tsquery internals or query text in generic exception logs.

## Ranking and navigation

Rank policy `search_rank_v1` uses `ts_rank_cd` weights in D/C/B/A order
`[0.1, 0.2, 0.4, 1.0]`, normalization mask 0, multiplied by
`exp(-ln(2) * max(0, epoch - published_at in seconds) / 21600)` (six-hour
half-life). Freeze `epoch` at the UTC floor to five seconds on first capture.
Convert the combined score to numeric and round to 12 decimal places for
deterministic sorting. Order score DESC, published_at DESC, id DESC. Equal-age,
otherwise comparable title hits outrank summary-only hits; age can change this.
Future publication times have age zero. Do not expose scores in the public body.

Capture the complete eligible matching ID order in the existing bounded Redis
snapshot system. Stop at 100,001 candidates to detect the 100,000-item cap; never
publish a truncated snapshot. Retain its 8 MiB per-snapshot, 128-snapshot and
64 MiB aggregate admission limits, shared with existing navigation. Encode only
ordinal/ID positions; the frozen rank need not be repeated in each public result.
Bind cursors to endpoint, folded query digest, category/publisher, normalization/
rank version and snapshot ID. Bind database generation in snapshot reuse identity
and verify it on continuation, using the existing generation observation. A
restored database must invalidate the old traversal. Limit may change between
pages and is part of response cache identity, not traversal identity.

Snapshots expire 60 seconds after capture, without renewal on reads. New arrivals
and newly matching rows require a fresh traversal. Existing members retain their
original ordinal even after rank changes; before materialization recheck current
eligibility, query match and filters. Removed/nonmatching members are skipped.
Inspect candidate IDs in bounded batches (at most 100 projected IDs per batch),
advance past every inspected ordinal, and continue until limit+1 surviving results
or exhaustion. Encode the last returned survivor as the continuation boundary;
lookahead must not skip its first unreturned survivor. Apply the same request SQL
budget to scanning removed candidates. Never claim a durable cross-request
database snapshot or guarantee rows that have become nonpublic remain present.

Expiry, eviction, missing snapshot or generation reset returns 400 invalid_cursor
and requires an explicit restart without cursor. Admission/store failure on a
first page returns 503 service_unavailable / Retry-After 5. Existing store behavior
maps an unreadable continuation to invalid_cursor; retain this distinction.
Version drift retries the entire owning read transaction at most twice, then 503;
caller-owned navigation transactions return 503 without rollback or publication.

## Public shapes and examples

Search returns the existing public ArticleView fields and page metadata:

```json
{
  "data": [{
    "id": 42, "title": "Tinubu meets state governors", "summary": null,
    "url": "https://example.org/news/42", "published_at": "2026-11-13T09:00:00Z",
    "publisher": {"id": 1, "slug": "example", "name": "Example", "website_url": "https://example.org"},
    "categories": [{"id": 1, "slug": "politics", "name": "Politics"}],
    "tags": [], "story_id": 7, "image": null
  }],
  "meta": {"next_cursor": "<opaque-signed-token>", "has_more": true}
}
```

These are target examples, not evidence of a registered route. Do not add article
polling metadata to search results; the Phase 4 updates protocol remains separate.

| Request | Target result |
|---|---|
| `/api/v1/search?q=Tinubu&category=politics&limit=20` | 200 ranked first page, envelope above |
| Same query/filters with `cursor=<token>` | 200 next surviving frozen-order page; final next_cursor null and has_more false |
| `/api/v1/search?q=Oyo` | 200 includes matching `Ọ̀yọ́` documents |
| `/api/v1/search?q=%22fuel%20subsidy%22%20-petrol` | 200 phrase match excluding petrol lexeme |
| `/api/v1/search?q=no-such-fixture-term` | 200 `{"data":[],"meta":{"next_cursor":null,"has_more":false}}` when no documents match |
| `/api/v1/search?q=x` | 400 invalid_search_query |
| `/api/v1/search?q=-Tinubu` | 400 invalid_search_query |
| `/api/v1/search?q=Tinubu&cursor=<expired>` | 400 invalid_cursor; restart explicitly |
| `/api/v1/search?q=Tinubu&limit=1000` | 422 validation_failed |

Example query problem:

```json
{"type":"about:blank","title":"Invalid search query","status":400,"code":"invalid_search_query","detail":"Query must contain 2 to 200 characters.","instance":"/api/v1/search","request_id":"<request-id>"}
```

Dependency failure uses the same problem fields with status 503,
code service_unavailable, title Service unavailable and sanitized detail;
Retry-After is 5. Quota rejection is 429 rate_limited with numeric Retry-After.

## Publisher autocomplete

Add optional `q` to `/api/v1/publishers`, preserving its existing envelope and
unfiltered order/cursors. Presence selects a distinct publisher-query binding;
an empty query never silently falls back to unfiltered discovery. Apply the same
text length/control policy, with no FTS syntax interpretation. Compare names
using lowercase folded text with C collation and literal prefix matching;
escape percent, underscore and backslash in LIKE. Punctuation remains literal.

If there is any active literal prefix match, return only that set: exact name
first, then normalized name ASC, slug ASC, id ASC. Otherwise, for query lengths
at least three after folding, use `pg_trgm` similarity against the full normalized
name at threshold strictly greater than 0.30. Two-character inputs have prefix
matching only. Fuzzy order is similarity DESC rounded to six decimals, then
normalized name ASC, slug ASC, id ASC. No substring fallback or fuzzy article
search. Freeze the selected prefix/fuzzy mode and IDs in its 60-second snapshot;
recheck activation and mode membership when materializing pages.

Add a GIN gin_trgm_ops expression index on the exact normalized name expression.
Stage 5.1 fixes that expression as `lower(public.search_fold_v1(name) COLLATE "C")`,
so lowercasing and comparisons use the same deterministic C collation. Queries
must use this expression to match the index; Latin diacritics are folded first.
Use the indexable `%` operator with transaction-local threshold 0.30, not a bare
similarity sort over the full table. Set the threshold only in an owning read
transaction; caller-owned navigation already fails without mutation. No-query
discovery and existing tag autocomplete remain on their current policies.

Stage 5.6 implements this behind the existing publisher facade in a separate
query service. The optional HTTP list schema selects mode by q presence and keeps
the original paging-only schema available for legacy callers. Exact lowercase
folding is performed in PostgreSQL before identity hashing. The strict score
comparison casts 0.30 to `real`, matching pg_trgm's float4 result and excluding
the exact boundary despite binary float4/float8 promotion differences.

Query snapshots use the existing generic `(mode, id)` position shape; mode must
be consistently prefix or fuzzy throughout. Empty results need no continuation
mode. The ordinal cursor binds v1.publishers.query, query digest, database
generation, search_fold_v1 and publisher_name_v1. Neither generic snapshot nor
cursor formats change. Capture/reuse identity drift retries fresh owning reads
under SearchBudget, and a final fresh read verifies generation. Live pages
recheck the frozen mode's membership and activation in at most 100-ID chunks.
New prefix arrivals cannot switch an existing fuzzy traversal. Renamed members
are retained only if still matching that mode; their original order stays frozen.

Publisher query mode shares the existing dedicated search ApplicationLimit by
presence of q on the exact publisher list path, before validation. It bypasses
the unfiltered response policy, which explicitly rejects q arguments, and stays
no-store until Stage 5.7's distinct bounded policy. This prevents unfiltered
pages/validators from being reused for queries. Unfiltered publisher discovery
and its tokens/response caching remain unchanged. See [verification](../phase-5-stage-5.6.md).

## Quotas, caching and resource budgets

Search and publisher query mode share a dedicated 30/minute per socket IP fixed
window in Redis, in addition to the existing shared 120/minute news budget.
Implement this as app configuration `SEARCH_RATE_LIMIT_PER_MINUTE=30`, validating
integers from 1 to 30; increasing the security ceiling needs a reviewed decision.
Invalid query-mode requests also count, including empty/repeated `q`; detect mode
by argument presence before validation. GET/HEAD, cache hits and conditional reads
count; OPTIONS is exempt. No-query publisher reads consume only the existing
budget. Exceeding either quota yields 429. Do not promise how many rejected reads
consume the other budget; preserve library enforcement order in tests. Limiter
Redis failure remains 503/Retry-After 5 without a process-local fallback. CORS
extends only to the exact search namespace, with existing origins/methods and no
admin coverage. Forwarding headers remain untrusted.

Stage 5.5 registers the search route and protection together. The existing
app-owned Limiter now has an additional ApplicationLimit with scope `search`,
independent of the existing `global` scope even when configured quota values
are equal. Namespace detection precedes validation and covers unmatched paths
and invalid methods; the common OPTIONS exemption still applies. Publisher query
mode joins this scope in Stage 5.6, when its route semantics are implemented;
ordinary publisher discovery retains the shared budget only. Configuration
rejects booleans, nonintegers and values outside 1–30. Search responses use the
existing HTTP hook to enforce no-store; the route advertises no 304, ETag, Age
or freshness deadline until Stage 5.7. See [verification](../phase-5-stage-5.5.md).

Before Stage 5.7, search is no-store. Then use existing version/generation-safe
response caching and HTTP adapters. Search depends on `global`, `categories`,
`tags`, `publishers`; publisher autocomplete depends on `publishers`. Reuse
commit-only publication. Include query digest, filters, limit/cursor, mode,
rank/normalization version, snapshot identity and applicable epoch in variants.
Do not introduce a Redis key per lexical term for invalidation.

Search representation freshness ends at the earliest of materialization+60s,
snapshot expiry and the next five-second UTC epoch, including continuations.
Publisher query representations end at materialization+60s or snapshot expiry.
Keep original Age/deadlines through weak ETag/304 responses. Revalidate scope,
generation and navigation before cache reuse. Cache hits retain existing bounded
freshness semantics; they do not run a per-row SQL recheck on every request.
Lost invalidation cannot extend the original deadline. Problems are no-store.
Response-cache failure may use no-store materialization only if required snapshot
and limiter dependencies still work; never replace frozen ordering with live rank.

The existing response cache bounds each entry at 4 MiB but has no aggregate
admission bound. Stage 5.7 must add a search/query-mode-only admission namespace:
at most 128 representations, 1 MiB each and 16 MiB total, with atomic accounting
and expiry cleanup, without a keyspace scan or eviction of unrelated responses.
The accounting and payloads must share an eviction unit, as in the snapshot
store. Admission refusal yields a no-store representation; it does not bypass
snapshot limits. Existing non-search response policies stay unchanged. Search
snapshots share the bounded navigation store. PostgreSQL request SQL time budget is 2000 ms cumulative
across retries and page-refill queries, enforced with remaining transaction-local
statement_timeout and a monotonic deadline. Cancellation ends an owning read
transaction and maps to 503/Retry-After 5 without leaking SQL; never roll back a
caller transaction. Do not change global database settings. This budget prevents
runaway work; it is not a substitute for the <150 ms HTTP p95 acceptance target.

Stage 5.3 implements owning reads with REPEATABLE READ, READ ONLY, ending only
their own transaction by rollback. Active caller sessions are rejected without
mutation. SEARCH_SQL_BUDGET_MS defaults to 2000 and may only be lowered within
1–2000. A shared monotonic SearchBudget and connection-local statement controls
cover preparation, selection and nested projections; retry transactions must
reuse the deadline. Setup/transport/pool waits cannot be forcibly interrupted by
statement_timeout. The exponent has a numerical 1000-half-life guard for ancient
dates, where the final twelve-decimal score is already zero. See the
[service report](../phase-5-stage-5.3.md) for the Stage 5.4 handoff.

Stage 5.4 uses existing cursor v2 ordinals with database generation in the signed
binding filters; no Phase 4 token format changes. Ordered ID snapshots retain
their original 60-second expiry. Scope identity is observed before the owning
database snapshot starts and verified after capture/reuse/materialization; a
fresh transaction verifies database generation before return. Drift retries the
whole read at most twice under the same budget. Streamed fetches refresh the
remaining timeout through a separate unnamed control cursor. See the
[navigation report](../phase-5-stage-5.4.md) for failures and the Stage 5.5 handoff.

## Migration and implementation boundaries

Stage 5.7 implements explicit query policies inside navigation-owned reads,
using core/query_cache.py and a separate public:query_responses:v1 hash. Payload
and expiry fields share one eviction unit; Lua performs bounded cleanup/admission
with no keyspace scan. Limits count encoded representation bytes; Redis allocator
and hash overhead are measured separately. The first atomic fill wins with its
original timestamps, and corrupt-body deletion compares the observed value.
The existing Phase 4 cache namespace and limits are unchanged.

Variant identity binds the application namespace, canonical query/filter/policy/
generation binding, limit, input cursor digest, continuation snapshot/mode where
known, and the search rank epoch. First-page keys select an automatic snapshot;
their checksummed representation references retain the selected snapshot ID and
its immutable mode, so publisher first-page hits can retain original Age across
five-second navigation reuse frames. Continuations validate before lookup. Hits
and fills verify represented snapshot shape, lifetime and result/cursor ordinals.
A final fresh database generation read and snapshot/scope checks precede HTTP
selection. Scope drift retries owning reads under the original SearchBudget;
cached data is never relabelled with a newly observed identity.

Search freshness is also capped at its prepared rank epoch+5, even if work crosses
that boundary. Snapshot/limiter failures retain their existing error policies;
response-only failures/admission refusal use a fresh no-store materialization.
The existing HTTP adapter supplies validators, original Age/deadlines and
bodyless HEAD/304. No invalidation writer is added: existing save, merge,
retention, source-disable and metadata writers already publish committed scopes.
Future manual/raw writers must still register intent through the same protocol.
See [verification, memory measurements and writer audit](../phase-5-stage-5.7.md).

Stage 5.1 adds a new reversible migration after c410001 (verify the actual head
then), stored article vector, its GIN index and the publisher expression index.
Use a schema-qualified SQL wrapper declared immutable with explicit function/
dictionary references and restricted search_path, security invoker. Its immutability
is an operational promise: pin the dictionary rules and version the fold function.
Changing rules requires recomputing stored vectors and rebuilding dependent
expression indexes, not merely replacing the function. Verify UTF8 encoding,
extension privileges and generated-expression validity on PostgreSQL 16.
Preserve shared extensions and editorial data on downgrade. Record table rewrite/
index locks and backup/maintenance requirements before applying populated upgrades.

No new Python dependency, search cluster, queue or API-layer model import is
needed. Schemas/services implement validation and business rules; routes stay thin.
OpenAPI/types change alongside actual routes in later stages, not this ADR.

## Acceptance workload

Stage 5.9 extends the isolated seed-410 100k fixture with a deterministic query
manifest. Measure each of: selective term (about 0.1% eligible hits), common term
(about 10%), phrase, phrase+exclusion, accented name, category+publisher filter,
no matches and continuation of a common query. Record actual hit counts and
expected first IDs before timing; no correctness failures are allowed.

For all eight scenarios, measure cold response cache with fresh legitimate query
variants/snapshots and warm response cache separately at concurrency 1 and 4,
20 warmups and at least 300 measured samples per cell. A cold snapshot scenario
must construct ordering; continuation setup occurs outside its measured interval.
Do not label a snapshot reuse as cold capture. Preserve actual protection and
distribute controlled source peers within both quotas. Require HTTP p95 <150 ms
in every declared search cell; retain failures. Measure autocomplete separately
(prefix, fuzzy, no match), reporting p95 without inventing an architecture target.
The intentionally over-capacity query is a correctness/resource test, not a
successful search latency cell. Retain raw samples, resource metadata and plans.
Stage 5.0 establishes this protocol; it supplies no search timing evidence yet.

## Sources and consequences

Stage 5.9 implements the matrix in the standalone lab. Cold variants use quoted
whitespace and preflight verifies identical parsed tsquery values with distinct
canonical identities. All setup finishes before timed request batches; warm
variants remain resident within each cell. Actual cache hits/captures classify
samples, with epoch misses retained separately. Ranked SQL adds its columns to
the shared eligibility SELECT, preserving the score/public policy while removing
a redundant Article self-join. No index scan is forced and no quota or SQL budget
is raised. See [verification and recorded failed targets](../phase-5-verification.md).

PostgreSQL 16 documents [web-search parsing and weighted ranking](https://www.postgresql.org/docs/16/textsearch-controls.html),
[indexable query-tree checks](https://www.postgresql.org/docs/16/functions-textsearch.html),
[immutable generated expressions](https://www.postgresql.org/docs/16/ddl-generated-columns.html),
[Unicode normalization](https://www.postgresql.org/docs/16/functions-string.html),
[unaccent dictionaries](https://www.postgresql.org/docs/16/unaccent.html), and
[trigram operators/indexes](https://www.postgresql.org/docs/16/pgtrgm.html).
The budgets, ranking decay, snapshot strategy and API errors above are project
decisions, not guarantees supplied by PostgreSQL.

Bounded complete snapshots trade memory/capture cost and a short expiry for stable
navigation. Broad results can fail admission; fuzzy fallback favors precision over
maximal recall. Dedicated quotas reduce CPU exposure. Local correctness, measured
performance, hosted execution and owner acceptance must remain separate statuses.
