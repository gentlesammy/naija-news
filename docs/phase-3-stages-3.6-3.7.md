# Phase 3 Stages 3.6–3.7 — Commit hooks and revalidation delivery

Date: 2026-11-06. These stages add scalar cache versions, transaction-local
invalidation, committed dictionary notifications, and an optional signed sender.
No database migration, public API contract, dependency, or seed activation changes
are required. Full classification/pipeline, duplicate-update, and retention wiring
remain Stage 3.8. Hosted integration CI remains Stage 3.9. The Next.js receiver
belongs to Phase 7 and is not implemented here.

## Invalidation and transaction ownership

`core.cache.invalidate_after_commit(scopes, *, session=None)` validates and
deduplicates plain scalar scope strings on the current transaction. Core imports
no business models. Supported scopes are `global`, `category:<slug>`, `tag:<slug>`,
`publisher:<slug>`, `story:<id>`, and the internal `tag_dictionary` scope.

Successful savepoint release merges its scopes into its parent without publishing.
Savepoint rollback discards only that savepoint's scopes, including successful
children it had absorbed. Outer rollback, failed flush/commit, and session close
discard unpublished work. Only successful outer commit increments versions and
calls the injected dispatcher. Listeners are installed once per process; pending
state belongs to the session transaction and owning Flask app and is cleared at
transaction end. Reusing sessions or creating another app does not reuse intent.

`services.articles.save_article` captures scopes before committing. The set covers
the story and the categories, tags, and publishers of all its members, because a
new count or lead can change an existing member's lists. Unchanged duplicate saves
register nothing. Logging metadata is also captured before commit, avoiding ORM
reloads after the database has committed. The post-commit path uses no SQL.

Redis or dispatcher failures are logged by exception class, without sensitive
exception text. They cannot roll back or turn a committed article into a failed
save. This is best-effort invalidation, not a database outbox. Future consumers
must enforce ADR 0002's hard 60-second data freshness lifetime and preserve data
age through cache layers.

The listener lifecycle uses SQLAlchemy's commit, rollback, soft-rollback, and
transaction-end events. See [SQLAlchemy SessionEvents](https://docs.sqlalchemy.org/en/21/orm/events.html).

## Redis version identity

`read_versions(scopes)` and `bump_versions(scopes)` atomically read/increment the
selected counters. Consumers must use `ScopeVersions.identity` as the key/ETag
component. It hashes the Redis server run ID, generation UUID, selected per-scope
epochs, scope names, and counters. Using counters alone is unsafe.

| Key/value | Purpose |
|---|---|
| `cache:generation` | Random generation UUID, initialized lazily |
| Runtime `INFO server` → `run_id` | Changes identity on process restart even when RDB/AOF restores old keys |
| `v:<scope>` | Nonnegative integer counter, initially zero, incremented atomically |
| `e:<scope>` | Random per-scope epoch, replaced if its counter/epoch is missing or corrupt |

Partial eviction repairs only the affected scope's epoch; unrelated identities
remain stable. A reset Redis database gets a new generation. A persisted restart
also changes the runtime server ID, so restored counters cannot revive an old
downstream identity. Counters are reset with a fresh epoch before exceeding the
Lua safe-integer bound. Noncanonical integer strings are repaired the same way.
An unavailable Redis server or invalid Redis key type raises an error to read
consumers, which must bypass caching rather than invent a zero version.

There is no `KEYS`, `SCAN`, response-key deletion storm, or business query in core.
Redis credentials must permit the used commands, including `EVAL` and
`INFO server`. This implements the current single Redis 7 stack. See
[Redis Lua execution](https://redis.io/docs/latest/develop/programmability/eval-intro/)
and [Redis server identity](https://redis.io/docs/latest/commands/info/).

## Tag dictionary notifications

`services.tags` installs ORM flush and ORM DML listeners for `Tag`/`TagAlias`.
Committed inserts, edits, deletes, bulk ORM updates, and seed additions register
`tag_dictionary`. Multiple flushes in one transaction still publish once. A seed
dry run or unchanged insert-only seed publishes nothing. Core never imports these
models; services register the scalar scope.

The existing reader key remains **`v:tag_dictionary`**, an integer string. No second
dictionary version namespace replaces it. Raw SQL or Core table operations outside
the tracked ORM paths must explicitly register their intent. Out-of-band database
edits are not automatically observed. The Stage 3.3 loader still has its 60-second
maximum age and five-second Redis-error cooldown; these cover a missed notification
or a restart that restores the same legacy dictionary counter.

## Fixed sender protocol

The body is UTF-8 JSON with sorted, unique tags and compact separators:

```json
{"tags":["articles","category:politics","story:812"]}
```

`global` maps to the frontend tag `articles`; category/tag/publisher/story scopes
keep their names. `tag_dictionary` has no frontend tag. A request contains at most
100 tags. Header `X-Revalidation-Timestamp` contains integer Unix seconds.
`X-Revalidation-Signature` is `sha256=<lowercase hex HMAC-SHA256>`, covering:

```text
ASCII(timestamp) + b"." + exact_request_body_bytes
```

Phase 7 must verify the original bytes with constant-time comparison and reject
timestamps more than 60 seconds old or ahead, even when their signature is valid.
It must validate tag names, enforce internal-only access, and make repeated
revalidation idempotent. Sender tests do not claim to implement that receiver.

All actual HTTP stays in the separate `core.security.post_internal_revalidation`
helper. It accepts no destination URL. The only target is the validated deployment
origin plus `/internal/revalidate`. Origins with userinfo, paths, query strings,
fragments, invalid ports, or control characters are rejected. Private Docker
networking is permitted only through this helper. Publisher `safe_fetch` remains
unchanged. The internal client disables redirects and environment proxies, bounds
timeouts and request/response sizes, and never logs secrets, signatures, or raw
HTTP failure text. HTTP errors and redirects are failed delivery attempts.

## Distributed debounce and recovery

`services.revalidation.queue_revalidation(tags)` records a fresh revision per tag
and a due time ten seconds after that tag's first pending event. Later commits
update its revision without extending that initial window indefinitely. Production
deadlines use Redis server time; tests inject time without sleeps.

A coalesced scheduling ticket publishes `revalidation.flush_pending` on the
consumed **`celery`** queue. The plain service claims at most 100 due tags under a
60-second owner lease and snapshots their revisions before HTTP. Acknowledgement
clears only matching revisions. Arrivals during HTTP remain pending for another
window; a successful acknowledgement enforces a ten-second per-tag cooldown.
Separate tags retain independent deadlines. Only the current lease owner can
acknowledge its snapshot. Expired snapshots are recovered atomically before the
next claim. A sender requires at least 30 seconds of lease time before HTTP.

If publication fails or a publisher dies between reservation and enqueue, pending
data remains. An enabled five-second beat sweep can drain due work without the
lost ticket. Expired consumer leases recover their bounded snapshot and preserve
newer revisions/deadlines. Retry budget is charged when claiming work, so consumer
crashes also count. Five attempts exhaust an unchanged revision; failed attempts
back off 10/20/40/60 seconds, while a new commit gets a new budget. Exhaustion is
logged. State keys expire after 24 hours of inactivity; pending tags have a
10,000-tag admission bound.

This is an at-least-once, best-effort sender. A lost HTTP acknowledgement can lead
to repeated idempotent revalidation. Redis loss or exhausted retries rely on the
60-second freshness backstop; no durable outbox or exactly-once HTTP guarantee is
claimed. A Redis outage does not undo committed news.

Alembic logging now preserves existing application loggers, so in-process migration
commands cannot silently disable retry-exhaustion warnings. Revision files and
their downgrade behavior are unchanged.

## Configuration and enablement

| Setting | Default / requirement |
|---|---|
| `REVALIDATION_ENABLED` | `false`; version publication still runs |
| `REVALIDATION_FRONTEND_ORIGIN` | `http://frontend:3000`; origin only |
| `REVALIDATION_SECRET` | Empty by default; enabled delivery requires a non-placeholder secret of at least 32 characters |

`.env.example` contains placeholders. The existing Compose backend `env_file`
already passes these settings to API, worker, and beat. Disabled delivery creates
no pending delivery work or recovery beat jobs. Keep it disabled until the Phase 7
receiver and external `/internal/*` denial exist. Then configure the same secret
on both sides, enable delivery, and recreate API/worker/beat so their settings and
code agree. No secret was generated or added to `.env` by this implementation.

Application composition injects the dispatcher and a scheduler bound to the owning
Celery app. Core/services/ingestion do not import tasks. The thin task accepts only
a primitive scheduling ticket. Eager Celery ignores countdown, so composition
rejects inline eager scheduling rather than recursively running future jobs;
tests inject a scheduling spy. Recovery jobs are enabled only with delivery.

## Verification

The isolated suite uses real PostgreSQL/Redis and mocked HTTP. It covers nested
commit/rollback, failed flush/commit, close/reuse, app lifecycle, exact scopes,
dictionary writes/seeds, reset/eviction/overflow, no post-commit SQL, fixed signed
bytes, target rejection, response bounds, disabled delivery, concurrent producers
and consumers, late arrivals, lost enqueue, stale acknowledgements, bounded HTTP
retries, and worker crashes. An independent consumer context verifies that delivery
observes a committed article. Real cross-process broker verification remains
Stage 3.9; these tests do not substitute for it.

Local checks use the existing backend development image and the isolated runner:

```powershell
docker compose run --rm --no-deps api sh -c 'ruff check . && ruff format --check . && python -m mypy app && lint-imports && bandit -r app -q'
./infra/scripts/test-backend.ps1 -PytestArgs @('--tb=short', '--show-capture=no')
```

Backend dependency audit reports no known vulnerabilities. Frontend lint,
typecheck, formatting, two unit tests, and production build pass. Its configured
high-severity audit threshold passes with one existing moderate advisory.
There are no API/schema changes, so no generated contract changes are needed.
Hosted CI and a fresh Git-history secret scan are not claimed.

| Backend check | Result |
|---|---|
| Ruff lint and format | Pass; 118 files formatted |
| Strict mypy | Pass; 61 application files |
| Import contracts | Six kept, none broken |
| Bandit | Pass |
| Full isolated pytest suite | 401 passed, including all 150 integration tests; no skips; 458.95 seconds |

The full run includes 67 new cases and the unchanged clustering quality gates.
Its 24 warnings are the existing Alembic `get_engine()` deprecation warnings.
The runner exited successfully and removed its disposable PostgreSQL/Redis
containers and network; development data was not used.
