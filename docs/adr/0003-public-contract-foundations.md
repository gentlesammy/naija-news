# ADR 0003: Public schema and cursor foundations

Date: 2026-11-09

Status: Implemented for Stage 4.1 at the owner's request. This does not close
Stage 4.0 or grant Phase 3/4 acceptance.

## Context

The health API already uses Flask-Smorest, Marshmallow, envelopes, and centralized
problem responses. Public news read operations need reusable input and output
contracts before services and routes are added. The Stage 4.0 content-deduplication
race fix, hosted checks, owner sign-off, and read consistency decisions remain
outstanding. These foundations do not depend on changing ingestion persistence.

## Decision

### Request validation

Query schemas reject unknown and repeated parameters, including identical repeats,
with HTTP 422. The pre-load check explicitly covers webargs' query parser, whose
default unknown-field policy otherwise excludes extra keys.

- Lists default to `limit=20`; accepted limits are integers from 1 through 100.
- IDs are positive signed-64-bit integers. Boolean, fractional, negative, Unicode
  numeral, and overflow values are rejected. Query/path decimal strings are accepted.
- Slugs contain lowercase ASCII letters/digits separated by single hyphens and
  are 1–100 characters. No case folding or trimming silently changes a filter.
- Article filters are `category`, `tag`, `publisher`, and `since`; story filters
  are `category` and `tag`. Filters may be combined. Known versus unknown filter
  resource lookup belongs to subsequent services, not schema validation.
- Article `since` requires a timezone-aware ISO timestamp and normalizes to UTC.
  Output timestamps use UTC with `Z`. Naive timestamps are rejected.
- Tag `kind` is `person`, `place`, `organisation`, or `topic`; optional `q` is
  1–100 literal characters. Query services must escape SQL LIKE wildcards rather
  than treating the input as regex or code.
- Clients cannot select arbitrary sorting; endpoint services select a fixed policy.
- `/updates` takes a required opaque `since` string of 1–4096 characters. Its
  eventual version protocol and bootstrap behavior still require Stage 4.0/4.6
  decisions. No invalidation counter arithmetic is implemented here.

### Cursor values and integrity

`core/pagination.py` knows no Flask configuration, database, Redis, or application
layers other than shared errors. Callers provide the clock and signing secret.
Future services obtain the secret from the existing validated `SECRET_KEY` config;
no new environment variable is needed. Key rotation invalidates existing tokens.

Wire format is unpadded canonical base64url JSON, a dot, and a lowercase SHA-256
HMAC. The MAC input is domain-separated with `naijanews.cursor.v1.`. The complete
token is at most 4096 characters. The signature is checked before JSON parsing.
The payload has exactly `v`, `binding`, `position`, `expires`, and `snapshot` keys;
duplicate members, unsupported versions, invalid types, and extra keys are rejected.
Encoding is opaque to clients, not encryption or authorization.

The binding hashes endpoint identity, sort policy, and normalized filters. Services
must pass a stable endpoint identity and canonical filters derived from validated
inputs (including UTC-normalized `since`), consistently on encoding and decoding.
Do not include the cursor itself or page size in filters. Filter key order does not
change the binding. Changing the requested page size therefore need not invalidate
a continuation. A token cannot be reused on another endpoint or filter combination.
The query field checks bounded wire syntax only. The read service must call
`decode_cursor` to verify integrity, binding, and expiry before querying the database.

Supported position shapes are primitives for later query implementations:

| Sort policy | Position | Intended use |
|---|---|---|
| `published_desc` | UTC ISO timestamp, positive ID | Article/member chronological boundaries |
| `category_order` | signed 32-bit sort order, slug, positive ID | Ordered categories |
| `name_asc` | name (up to 200 characters), slug, positive ID | Tags and publishers with deterministic ties |
| `snapshot_order` | positive ordinal | Ranked story snapshot continuation |

An optional snapshot identity is exactly 32 lowercase hexadecimal characters;
`snapshot_order` requires it. Expiry is an integer UTC epoch second and is mandatory.
Equality with the expiry time is expired. Malformed, tampered, mismatched, and
expired cursors raise `InvalidCursor` (HTTP 400, `code="invalid_cursor"`). Existing
`ValidationFailed` and Marshmallow/webargs validation retain HTTP 422. The shared
problem handler preserves numeric status and `X-Request-ID`/`request_id`.

This codec does **not** create, read, or freeze snapshots. Services must later check
snapshot existence and eligibility, fail missing/expired snapshots with
`InvalidCursor`, and implement the approved concurrent/backdated insertion policy.
Lifetime, storage bounds, cleanup, and the first-page traversal boundary are still
Stage 4.0/4.3/4.5 work. The encoder requires a caller-supplied future expiry rather
than introducing an arbitrary global lifetime.

### Public response allowlists

Domain schemas declare every exposed field. Shared query, field, and metadata
primitives live in `schemas/public.py`; the existing problem schema remains in
`schemas/common.py` and health behavior is unchanged.

| Resource | Public fields |
|---|---|
| Category | `id`, `slug`, `name` |
| Tag | `id`, `slug`, `name`, `kind` |
| Publisher | `id`, `slug`, `name`, `website_url` |
| Article | `id`, `title`, nullable `summary`, `url`, `published_at`, `publisher`, `categories`, `tags`, `story_id`, `image` |
| Story | `id`, `lead_article`, `publisher_count`, `score`, `last_updated_at`, `other_outlets` |
| Story detail | Story fields plus a bounded `articles` page |
| Updates | `version`, nonnegative integer `new_count` |

Envelopes have `data` and `meta`. Lists and story detail use
`meta: {next_cursor: string | null, has_more: boolean}`; ordinary details and updates
use `meta: {}`. Story detail's cursor refers to the member page. `other_outlets`
contains at most three public publisher objects; article pages contain at most 100
items through the service's validated limit.

`image` is always present and null, even if the object passed to the schema contains
an origin URL or an image model. No source image URL, publisher logo URL, feed URL,
review information, flags, fetch errors, keywords, or alias metadata is allowlisted.
Phase 6 may add a trusted media object behind this nullable field; its exact shape
requires the media contract and generated client update before release.

Marshmallow dumping filters fields; it does not enforce database eligibility or
validate array bounds during serialization. Later services must produce eligible,
bounded projections and avoid lazy loading internal relationships. These schemas
alone cannot make a held article safe to expose.

## Consequences and verification

There are no new production routes, dependencies, migrations, response cache, or
read services in Stage 4.1. The generated public OpenAPI document and client types
remain health-only until blueprints reference the new schemas. Do not advertise
unimplemented endpoints by manually adding them to the spec.

Codec, schema, and test-only Flask-Smorest route tests cover untrusted inputs,
scope binding, expiry, nested allowlists, null media, and HTTP errors. See
[Stage 4.1 evidence](../phase-4-stage-4.1.md) for actual checks and remaining gates.

Stage 4.0 follow-up: [ADR 0004](0004-public-read-consistency.md) settles the remaining consistency decisions and adds required article-page `meta.updates_version`. Its future v2 cursor, state migration, and snapshot implementations remain assigned to their delivery stages.
