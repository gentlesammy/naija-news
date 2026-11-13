# Phase 4 public API handoff

Date: 2026-11-12. Baseline commit: `844afad` (Stages 4.7–4.9).
Last local acceptance verification: 2026-11-13, with 784 passing tests including
315 integration cases and all mandatory requirement groups passing. Performance
acceptance is still pending: final cold article p95 is 109.67 ms and catch-up
polling p95 is 53.34 ms at concurrency 1. Full scenario results and conditions
are in the verification report.
Stages 4.10–4.11 add acceptance tooling, snapshot race regressions and this
handoff. See [verification](phase-4-verification.md) and
[ADR 0009](adr/0009-public-api-acceptance-and-isolated-benchmarks.md).
Hosted CI is deferred by the owner; this checkout has no Git remote. Phase 4
sign-off is pending and Phase 5 has not started.

## Public contract

All paths below start with `/api/v1`. GET and HEAD are supported; list limits
default to 20 and accept 1–100. Success bodies use `{data, meta}`. Detail metadata
is `{}` unless coverage is paginated. Unknown/repeated query keys and invalid
values return 422. Malformed, expired or incorrectly bound cursors return 400
`invalid_cursor`. Missing or nonpublic resources return 404.

| Path | Filters and result |
|---|---|
| `/articles` | `category`, `tag`, `publisher` slugs; timezone-aware `since`; `limit`, `cursor`. Newest `published_at`, then ID descending. `meta` includes `next_cursor`, `has_more`, `updates_version`. |
| `/articles/{id}` | One public article. |
| `/categories` | `limit`, `cursor`; ordered by editorial sort order, slug and ID. |
| `/tags` | `kind` (`person`, `place`, `organisation`, `topic`), case-insensitive literal substring `q` (1–100 characters), `limit`, `cursor`; active tags in name/ID order. |
| `/tags/{slug}` | One active tag. |
| `/publishers` | `limit`, `cursor`; active publishers in name/ID order. |
| `/publishers/{slug}` | One active publisher. |
| `/stories` | `category`, `tag`, `limit`, `cursor`; frozen ranked order/scores with current public coverage. Both filters must match the same eligible member. |
| `/stories/{id}` | `limit`, `cursor`; story plus a bounded, chronologically paginated `articles` collection. |
| `/updates` | Required `since=initial` or the last returned polling version. Global `new_count` and a new `version`; `meta={}`. |
| `/health`, `/health/ready` | Liveness and actual PostgreSQL/Redis readiness; no query parameters. |

Article fields are `id`, `title`, nullable plain-text `summary`, publisher article
`url`, UTC `published_at`, nested `publisher`, `categories`, active `tags`,
`story_id`, and `image` (always null until Phase 6). Publisher fields are `id`,
`slug`, `name`, `website_url`; categories have `id`, `slug`, `name`; tags add
`kind`. Story fields are `id`, `lead_article`,
`publisher_count`, `score`, `last_updated_at`, and up to three `other_outlets`.
Story detail additionally includes the coverage page. There are no publisher
image URLs, article bodies, feed credentials, moderation fields or internal
classification details in the public projection.

Article `since` is an inclusive publication-time lower bound, normalized to UTC.
Reference name ordering uses lowercase name, slug and ID with deterministic
database collation; category ordering uses editorial sort order, slug and ID.

The complete field definitions and response headers live in
[OpenAPI](openapi/v1.json); frontend types are generated into
`frontend/src/lib/api/schema.d.ts`. The frontend remains a health shell.

## Eligibility and traversal

Public articles must be visible and nonduplicate, with active feed and publisher
and matching feed ownership. Every nested lead/member obeys the same rule;
inactive tags are omitted. Empty public stories are omitted. Ranking uses all
eligible members, even when filters select only some members. Distinct publisher
counts, valid locked manual leads and deterministic fallback leads remain live.

Article/coverage cursor v2 expires after 15 minutes and binds the endpoint (including story ID), normalized
filters, sort, database generation, arrival watermark and chronological position.
It excludes arrivals committed after traversal starts, including backdated news.
It is navigation, not an immutable history: removals and visibility changes still
apply. Keep all original filters when following `next_cursor`; stop when
`has_more=false`. Do not decode or construct tokens in the frontend.

Metadata and ranked navigation snapshots last at most 60 seconds. Ranked order
and scores use a five-second UTC reference epoch; later pages re-read eligibility,
leads and counts. Snapshot expiry/eviction/reset requires restarting pagination.
The bounded Redis store admits at most 128 snapshots, 100,000 items per snapshot,
8 MiB per payload and 64 MiB aggregate payload. Admission/unavailable snapshot
storage returns 503/Retry-After 5 instead of an invented empty page. Repeated
identity drift restarts only an owning read transaction and then fails safely;
caller-owned write transactions are preserved and cannot publish shared snapshots.

## Polling semantics

Use an article page's `meta.updates_version` as the baseline matching that list,
or `/updates?since=initial` for a fresh observation (`new_count=0`). Polling tokens
are separately signed, global and valid for 24 hours. One PostgreSQL statement
observes the committed watermark and counts currently eligible first-public
arrivals after the supplied sequence through that observation. It is not a Redis
version-counter difference. Duplicate replays, rolled-back saves, metadata edits,
retention and re-enabling previously public articles do not allocate new arrivals.
An arrival removed from public eligibility before polling is not counted.

Replace the saved polling version with each successful response's `data.version`.
On `400 invalid_update_version` (expired/reset/unknown generation/future boundary),
discard it and explicitly resynchronize with `since=initial` and a fresh list.
Database failure returns 503; Redis reset does not fabricate an exact count.
Every polling response, including failures, is `Cache-Control: no-store`.

## Cache, validators and failures

| Resource | Version dependencies |
|---|---|
| Article list/detail, story list/detail | `global`, `categories`, `tags`, `publishers`; supplied filter scopes; story scope for detail/embedded article story |
| Categories | `categories` |
| Tags list/detail | `tags` (tag metadata producers also invalidate the dictionary) |
| Publishers list/detail | `publishers` |

Keys include the complete version identity (Redis server/generation/scope epochs),
application/schema/endpoint/normalized variant, cursor hash and, for stories,
ranking epoch. Cache fill verifies versions around SQL; schemas allowlist both
stored and outgoing projections. Writers publish only through
`invalidate_after_commit`. Future raw SQL metadata writers must register the
appropriate plural scope explicitly; TTL is a fallback, not proof of immediate
invalidation for an unregistered producer.

Reusable news responses supply weak ETags. `If-None-Match` supports weak/strong
equivalents, multiple validators and `*`. Matching GET/HEAD returns bodyless 304;
keep the prior body. HEAD 200 has no body and retains the GET content length.
`Age`, `Date`, `Expires` and `Cache-Control: public, max-age=N, must-revalidate`
preserve the original materialization deadline. N is at most 60 seconds, shorter
for snapshot expiry and the next story epoch. A hit or repeated 304 cannot renew
the representation. Expired data is read again even if invalidation was lost.

Uncertain version/response-cache state uses a no-store database response when
navigation permits. Snapshot-dependent reads may require 503 instead. Health,
polling and problem responses are no-store. All failures use numeric `status`,
stable `code`, request ID and `application/problem+json`; do not cache them.
This fallback presumes a healthy limiter: a total Redis outage fails news
requests closed before any response-cache database fallback can run.

All news routes share 120 requests/minute per socket IP through Redis, including
HEAD, malformed requests, hits and 304. The first request starts a fixed window.
429 uses `rate_limited` and numeric `Retry-After`; limiter failure is closed with
503/Retry-After 5. Health, docs and OPTIONS are exempt. Redis reset starts new
budgets. Forwarded headers are ignored. A future proxy deployment needs its own
reviewed trusted-hop configuration. Exact configured origins receive read-only
CORS on public news/health, without credentials. Admin paths receive none.

## Copyable requests and Phase 7 consumption

```bash
curl -i 'http://localhost:5000/api/v1/articles?limit=20&category=politics'
curl -i 'http://localhost:5000/api/v1/stories?limit=20'
curl -i 'http://localhost:5000/api/v1/tags?q=abu&kind=place'
curl -i 'http://localhost:5000/api/v1/updates?since=initial'
# Substitute a returned validator/token, preserving query filters:
curl -i -H 'If-None-Match: W/"RETURNED_ETAG"' 'http://localhost:5000/api/v1/articles?limit=20'
curl -G --data-urlencode 'since=RETURNED_VERSION' 'http://localhost:5000/api/v1/updates'
```

Phase 7 must use the generated client types, render plain text, keep source links
with `target="_blank" rel="noopener noreferrer"`, retain bodies on 304, honor
Retry-After, restart invalid navigation explicitly, and preserve the remaining
freshness budget in every Next.js/CDN layer. Do not start a new 60-second timer
after a backend cache hit. Browser and SSR caches must implement the same hard
age bound. Refresh delivery stays disabled until the signed receiver and external
nginx denial of `/internal/*` exist. The backend sender alone does not implement
the full frontend freshness contract.

## Operations and boundaries

Apply migrations before updated workers/API. `c430001` provides arrival state;
it remains essential. New `c410001` adds the two reverse association indexes.
Its downgrade removes only those indexes and preserves assignments/arrivals;
older code is schema-compatible. Index creation takes table locks, so schedule
it before processes with a maintenance window for populated databases.
Rebuild the dev image for the pinned validation packages.
No credentials are committed and no benchmark database uses application data.
The verification report records current migration requirements and commands.
Do not downgrade arrival state under running workers; it removes paging/polling
state and a new generation requires clients to restart. Snapshot/response caches
are bounded/ephemeral; refresh pending work expires after 24 hours of inactivity.

Keep D18 seed drafts inactive and existing editorial data intact. Search is Phase
5; trusted media/storage is Phase 6; the news frontend/receiver is Phase 7.
Admin, proxy/deployment, AWS and backups remain their later phases. No arbitrary
URL fetch endpoint, S3 integration, new frontend news UI or production deployment
is included in this batch.
