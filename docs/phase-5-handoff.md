# Phase 5 search handoff

Date: 2026-11-14. Application checkpoint: `b5ca390` on
`feat/phase-4-prerequisites`. Stage 5.10 delivers this documentation for review.
**Phase 5 is not signed off:** performance acceptance failed, hosted CI is
owner-deferred, and owner approval remains pending.

## Acceptance ledger

| Gate | Status and evidence |
|---|---|
| Application implementation, Stages 5.0–5.9 | Delivered locally in `b5ca390`; [plan](../milestone5_plan.md) and [ADR 0010](adr/0010-search-contracts.md) |
| Stage 5.10 consumer/operator handoff | Delivered for owner review; documentation completion does not grant phase acceptance |
| Local backend correctness | Passed: 1,111 tests, 548 integration cases, no skips/xfails; all 14 Phase 4 and seven Phase 5 requirement groups passed |
| Contracts and static checks | Recorded passing Ruff, strict mypy on 103 app files, six import contracts, Bandit and byte-identical OpenAPI/types regeneration |
| Search performance | Failed: only 6/32 search cells passed; 44 search/autocomplete cells attempted, 31 sample-complete and 30 workload-correct |
| Selective FTS GIN plan | Observed; no index scan was forced |
| Autocomplete measurements | All 12 cells passed sampling/correctness; no architecture latency target was defined for autocomplete |
| Post-measurement cancellation fix | Real PostgreSQL regressions passed for both routes: raw psycopg cancellations return sanitized 503/Retry-After 5 and recover the session |
| Full performance matrix after that fix | Not rerun; measured 500/503 failures remain in the original evidence |
| Hosted CI | Not run: no configured remote; setup explicitly deferred by the owner |
| Phase 3/4 obligations | Still pending where previously recorded; the Phase 4 regression comparison passes only 5/16 latency targets |
| Owner Phase 5 sign-off | Pending; this implementation request is not sign-off or a waiver |

[Verification](phase-5-verification.md) contains the workload, hardware, exact
commands, failed trials and comparison tables. The
[Stage 5.9 manifest](evidence/phase5/stage590-verification.json) links source and
artifact digests; [final measurements](evidence/phase5/stage590/final/report.json)
and [post-fix quality checks](evidence/phase5/stage590/correctness-postfix/quality-checks.json)
retain the machine-readable results. Compressed JUnit and requirement ledgers are
under `evidence/phase5/stage590/correctness-postfix/`; raw samples and profiles are
under `evidence/phase5/stage590/final/`.

Those digests describe the recorded checkpoint. This documentation stage does not
rewrite historical measurements or hashes to imply a new application run.
The [Phase 4 handoff](phase-4-handoff.md) and
[operator checklist](phase-0-4-operator-checklist.md) retain earlier obligations.

## Contract for web and mobile consumers

Both clients consume `/api/v1`. The current Next.js UI is still a health shell;
its client module currently implements health access only. Future web search calls
belong in `frontend/src/lib/api/client.ts`, using the
[generated types](../frontend/src/lib/api/schema.d.ts) from the
[committed OpenAPI](openapi/v1.json). A mobile client uses the same endpoint,
pagination, error and freshness rules.

| Endpoint | Accepted query keys | Behavior |
|---|---|---|
| `GET /search` | Required `q`; optional `category`, `publisher`, `limit`, `cursor` | Ranked public articles; category/publisher are slugs and combine with AND |
| `GET /publishers?q=...` | `q`, `limit`, `cursor` | Active publisher name prefix, with bounded fuzzy fallback |
| `GET /publishers` | `limit`, `cursor` | Existing discovery behavior; omit `q` to select this mode |

Limits default to 20 and accept 1–100, without clamping. Unknown or repeated keys
are rejected, including repeated `q`. Search does not accept `tag`, `since` or a
caller-selected sort. Discover filter slugs through the public category/publisher
routes. A missing category or missing/inactive publisher filter returns 404;
an existing filter with no matches returns an empty 200.

### Query text and examples

`q` has 2–200 Unicode code points after NFC normalization and trimming. Permitted
whitespace is mapped to spaces; invalid controls/surrogates are rejected. SQL folding
has a separate 4096-byte UTF-8 ceiling. PostgreSQL's versioned folding and `simple`
configuration handle accents and lexemes: `Oyo` can match `Ọ̀yọ́`. This is not
universal transliteration or English stemming.

Article search uses PostgreSQL web-search syntax: adjacent terms, quoted phrases,
uppercase `OR` in examples, and `-term` exclusions. It follows PostgreSQL's tolerant
quote parsing. Punctuation-only, negative-only and otherwise non-indexable/unbounded
article queries return 400. There is no article fuzzy fallback or HTML highlighting.
Phrases use the concatenated title/summary vector, including possible adjacency
across that boundary.

Examples are paths under `/api/v1`; URL-encode values rather than concatenate user
input into a query string:

| Request | Result semantics |
|---|---|
| `/search?q=Tinubu&category=politics&publisher=punch&limit=20` | Matches both existing filters, ordered by relevance/recency |
| `/search?q=%22fuel%20subsidy%22%20-petrol` | Phrase match excluding the petrol lexeme |
| `/search?q=Tinubu%20OR%20subsidy` | Either positive term |
| `/search?q=Oyo` | Includes eligible accent-folded matches |
| `/publishers?q=Punch` | Exact/prefix active names; no fuzzy supplement if any prefix exists |
| `/publishers?q=punchng` | Fuzzy fallback if no active literal prefix matches and the folded query has at least three characters |
| `/publishers?q=` | 400 `invalid_publisher_query`; omit `q` for discovery |

Publisher query mode treats its text literally, without article search operators.
Percent, underscore and backslash are literal prefix characters. Prefix order is
exact normalized name first, then normalized name, slug and ID. Only when the
active prefix set is empty can a folded query of at least three characters use
full-name trigram similarity strictly greater than 0.30. Fuzzy order is similarity
rounded to six decimals descending, then normalized name, slug and ID. Two-character
queries are prefix-only. Inactive publishers are excluded; an active publisher
need not have articles. No substring fallback is added.

### Responses, ranking and navigation

Success is `{ "data": [...], "meta": { "next_cursor": ..., "has_more": ... } }`.
No match is exactly an empty list with `next_cursor: null` and `has_more: false`.
Search articles expose `id`, `title`, nullable plain-text `summary`, publisher
article `url`, UTC `published_at`, nested `publisher`, `categories`, active `tags`,
`story_id` and `image` (currently null until Phase 6). Publisher objects expose
`id`, `slug`, `name`, `website_url`. Scores, vectors, feed credentials and moderation
fields are excluded. Search has no article-list `updates_version` metadata.
Render text as text, convert UTC to WAT in the UI, and open article links with
`target="_blank" rel="noopener noreferrer"` on the web.

Article rank is `search_rank_v1`: title weight A outranks comparable summary weight
B, multiplied by six-hour recency decay at a five-second UTC epoch. The SQL weights
in D/C/B/A order are `[0.1, 0.2, 0.4, 1.0]`; scores round to 12 decimal places.
Order is score descending, publication time descending, ID descending. Recency can
outweigh a title/summary comparison. Future publication times have zero age.

Start without a cursor, then pass the opaque `meta.next_cursor` with the same
endpoint, query and filters. Keep the exact input text stable throughout traversal;
clients should not attempt to reproduce the server's folded identity. `limit` may
change. Stop when `has_more` is false. Never edit tokens or reuse them across search,
publisher query mode, or unfiltered discovery.

Ordering is frozen in an original 60-second snapshot. New/newly matching rows
require a fresh traversal. Materialization rechecks visibility and membership,
skips removed/nonmatching rows and refills with bounded batches. Publisher mode
also freezes prefix/fuzzy selection: a later prefix arrival does not switch an
existing fuzzy traversal. Response-cache hits retain bounded cached projections
until invalidation/deadline; they do not re-query each row on every hit.

Expiry, eviction, database-generation or query/policy mismatch returns
`400 invalid_cursor`. Clear the old result traversal and restart without the cursor;
do not append a restarted first page to old pages. Reads never renew snapshot expiry.
The store caps complete snapshots at 100,000 items, 8 MiB each, 128 snapshots and
64 MiB total. Capacity failures return 503, never a silently truncated result set.

### Caching, quotas and failures

Use actual `Cache-Control`, `Age`, `Expires` and weak `ETag` values. Search freshness
ends at the original next five-second rank boundary; publisher query freshness ends
within 60 seconds and the original snapshot deadline. Hits and repeated 304s retain
the original age/deadline. Some reads have no shareable freshness and use `no-store`.

Send `If-None-Match` only when a matching body is retained for that exact request
variant (endpoint, query/filters, limit and cursor). A 304 has no body; reuse the
retained body. If it is unavailable, fetch unconditionally. HEAD is also bodyless
and still performs a protected read. Never treat a 304 as an empty result page.

All news reads share 120/minute per socket IP. Search and publisher query mode
also share 30/minute per socket IP. Invalid input, HEAD, cached and conditional
requests count. OPTIONS, probes and docs are exempt. Do not rely on forwarding
headers to obtain a different identity. Browser CORS is limited to exact configured
public origins and GET/HEAD/OPTIONS; admin paths have no public CORS.

| HTTP/code | Client action |
|---|---|
| 400 `invalid_search_query` / `invalid_publisher_query` | Revise the text; empty publisher `q` is not discovery |
| 400 `invalid_cursor` | Explicitly restart the traversal without a token |
| 404 `not_found` | Select an existing public filter/resource |
| 422 `validation_failed` | Correct unknown/repeated keys, invalid slug syntax or out-of-range limits |
| 429 `rate_limited` | Observe numeric `Retry-After`; debounce autocomplete and avoid retry bursts |
| 503 `service_unavailable` | Observe `Retry-After: 5` and back off; a later expired cursor still requires an explicit restart |

Problems use `application/problem+json` with numeric `status`, `code`, `request_id`
and optional `detail`, plus `X-Request-ID`; they are no-store. Quota/limiter checks
precede validation. Structural errors precede text errors, then cursor syntax; SQL-dependent
folding/semantic checks follow. See ADR 0010 for combined-error precedence.

Response-store failure/admission refusal can produce a fresh no-store response
only while snapshot/version and limiter dependencies remain healthy. First-page
snapshot/store/capacity/read-budget failures return 503. An unreadable continuation
returns `invalid_cursor`. Limiter Redis failure always fails closed with 503,
including cached/conditional requests. There is no worker-local fallback. Query
responses have separate atomic limits of 128 entries, 1 MiB each and 16 MiB total
encoded bytes; Redis overhead is additional.

## Migration and operations

The head is **c510001**, after **c410001**, after **c430001**. Apply the complete
chain with updated migration code before running models/writers that expect the
generated search column. [Stage 5.1](phase-5-stage-5.1.md) records populated upgrade,
downgrade and maintenance evidence. This handoff performs no live migration.

### Backup, upgrade and rollback

1. Schedule a maintenance window; identify the current revision, application/image
   version and tested PostgreSQL image digest. Stop API/worker/beat and any other
   writers. Keep PostgreSQL/Redis data volumes. Ordinary `docker compose down -v`
   is not a migration or backup procedure.
2. Take a custom-format backup, copy it outside the container and Git checkout, record its
   checksum and validate it with an isolated restore drill before relying on it.
   The following PowerShell example uses the nonsecret database/user defaults in
   `.env.example`; replace them if configured differently. Keep normal database
   authentication, and do not put passwords in command history. Set the backup
   directory to an existing secured location before running the example.

   ```powershell
   $phase5BackupDirectory = 'C:\NaijaNewsBackups'
   $phase5BackupName = 'phase5-before-' + [DateTime]::UtcNow.ToString('yyyyMMddTHHmmss') + '.dump'
   $phase5BackupPath = Join-Path $phase5BackupDirectory $phase5BackupName
   $phase5ContainerBackup = '/tmp/' + $phase5BackupName
   docker compose exec -T postgres pg_dump --format=custom --username=naijanews --dbname=naijanews --file=$phase5ContainerBackup
   # Check each exit code before proceeding.
   docker compose cp "postgres:$phase5ContainerBackup" $phase5BackupPath
   Get-FileHash -LiteralPath $phase5BackupPath -Algorithm SHA256
   docker compose exec -T postgres pg_restore --list $phase5ContainerBackup
   ```

   `pg_restore --list` checks the catalog, not a successful restore. Restore with
   `pg_restore --exit-on-error` into a separately provisioned isolated PostgreSQL 16
   recovery database using matching extension packages and planned roles/grants.
   Verify schema/revision, representative data/relationships and application reads.
   Attach no scheduler, ingestion worker or truncating pytest fixtures to that drill.
   The benchmark loader refuses restored/nonempty databases and is not a restore tool.
   Automated production backup/deploy scripts remain planned.
3. Confirm UTF8 encoding and available `unaccent`/`pg_trgm` packages in `public`.
   The migration role needs table ownership/ALTER and CREATE on `public`; absent
   trusted extensions also require CREATE on the database. Resolve extension
   placement conflicts explicitly. Preserve runtime usage/execute rights without
   granting runtime migration privileges.
4. From the updated release, run `docker compose run --rm --no-deps migrate` and
   confirm `docker compose run --rm --no-deps api flask --app wsgi db current`
   reports c510001. A populated generated-column addition rewrites the article
   table under an ACCESS EXCLUSIVE lock; normal GIN builds block writes. Budget
   space for table/index copies and WAL, and rehearse duration/locks on a restored
   representative database. Resume updated processes after verification.
5. To roll back, stop updated processes and prepare a release compatible with
   c410001, without the search-vector ORM expectation. Using migration code that
   contains c510001, run `docker compose run --rm --no-deps api flask --app wsgi db downgrade c410001`,
   then start that compatible release. Never drop the column while updated writers
   run. Downgrade removes the search indexes/vector/fold wrapper and preserves
   extensions, article/source data and editorial links. A backup restore is a
   separate recovery operation requiring the matching code and permission plan.

PostgreSQL computes vectors for existing rows during upgrade and for normal inserts
and title/summary edits afterwards. Ordinary ingestion needs no manual reindex.
Keep the immutable v1 fold function and tested unaccent rules pinned. Dictionary,
extension or normalization changes require reviewed versioning, recomputation of
stored vectors, rebuilding affected expression indexes and fresh planner statistics.
REINDEX alone cannot recompute a stored generated vector. Register affected cache
invalidation through `invalidate_after_commit` in the owning maintenance transaction;
publish only after commit. A database restore must invalidate old traversal/cache
identities. There is no shipped one-command restore/generation-reset workflow;
plan that recovery explicitly rather than replay old cursors or flushing shared
Redis, which also holds limiter/broker state.

### Bounded diagnostics

Use authenticated operator access. Catalog checks below do not scan the article
table; inspect readiness at `/api/v1/health/ready` and bounded logs with request IDs.
Never paste credentials, raw query text or publisher content into generic error logs.

```sql
SELECT version_num FROM alembic_version;
SELECT e.extname, e.extversion, n.nspname
FROM pg_extension e JOIN pg_namespace n ON n.oid = e.extnamespace
WHERE e.extname IN ('unaccent', 'pg_trgm');
SELECT attname, attgenerated, attnotnull
FROM pg_attribute
WHERE attrelid = 'public.articles'::regclass AND attname = 'search_vector';
SELECT indexname, indexdef FROM pg_indexes
WHERE schemaname = 'public'
  AND indexname IN ('ix_articles_search_vector', 'ix_publishers_name_search_trgm');
```

Query indexes must use the committed fold/config expressions; publisher names use
`lower(public.search_fold_v1(name) COLLATE "C")`. GETs do not repair vectors or
commit writes. The application caps search at a cumulative 2000 ms read/SQL budget
across retries/refills; raw control-cursor cancellations now map to sanitized 503.
Do not raise ceilings, force index scans, run unbounded diagnostics, or flush shared
Redis as a performance remedy. An unexpected 500 needs its request ID and bounded
redacted diagnostic context.

Run correctness and performance sequentially with the standalone runners, using a
fresh output name and the exact commands in [verification](phase-5-verification.md).
Do not combine benchmark/test Compose files with development Compose or point
truncating fixtures at development data. The benchmark records real HTTP, SQL
statement counts, actual cache/capture states, raw errors and resource budgets;
its failures remain acceptance blockers. Full 100k timing has not been repeated
since the cancellation fix.

## Owner and GitHub closure actions

1. Address the failed search latency/resource cells and incomplete sampling; rerun
   the entire agreed matrix after changes. Require correct results, complete
   sampling and p95 below 150 ms in every search cell. Preserve failed runs and
   rerun affected Phase 4 scenarios. Any revised acceptance requirement requires
   an explicit owner decision with rationale, scope and date.
2. When the owner ends the hosted-CI deferral, create/configure the GitHub repository
   and remote, push the feature branch, open a PR, enable Actions, obtain the first
   green hosted run and configure required checks/branch protection. Existing local
   workflow files and local success are not hosted execution. Record actual run/PR
   links once available; none are claimed now. Never push directly to `main`.
3. Review this handoff, the Phase 4 obligations and dependency/base-image follow-ups
   retained in [Stage 5.7](phase-5-stage-5.7.md) and [Stage 5.8](phase-5-stage-5.8.md).
   D18 review drafts remain inactive and refresh delivery remains disabled until
   the Phase 7 receiver and internal-path denial exist.
4. Record owner name/date, accepted evidence commits, performance disposition,
   hosted-CI disposition and retained Phase 3/4 obligations before formal sign-off.
   Current decision: **pending**. No performance waiver or owner approval is inferred
   from requesting Stage 5.10 documentation. The owner can review this handoff now;
   phase acceptance remains pending until required gates pass or are explicitly revised.

## Stage 5.10 verification scope

This stage changes documentation only. Local documentation checks on 2026-11-14 passed:

- All 156 internal links/anchors across the seven changed documents resolve.
- Both query parameter sets, seven request examples, limits, statuses, bodyless
  304 declarations and response allowlists agree with committed OpenAPI/schemas.
- Migration revision/down-revision pairs and reversible functions agree with
  c510001 → c410001 → c430001; Compose services/upgrade commands and documented
  nonsecret database/user defaults were checked against source.
- All 241 historical artifact SHA-256 digests match. Decompressed JUnit confirms
  1,111 tests with zero failures/errors/skips; requirement ledgers retain 548 selected
  integration cases and all 14 Phase 4/seven Phase 5 groups passed.
- Final measurement data confirms 44 cells, 31 sample-complete, 30 workload-correct,
  6/32 search cells accepted, all 12 autocomplete cells complete/correct and selective
  GIN use. Git has no configured remote. `git diff --check` passes.

These checks do not rerun application tests, benchmarks or audits, change generated
contracts, deploy, migrate a database or configure a remote.
The 1,111-test result and failed performance data above remain the recorded Stage
5.9 results, not a new runtime run for this handoff.
