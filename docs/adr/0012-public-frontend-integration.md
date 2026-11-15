# ADR 0012: Public frontend integration and freshness

Date: 2026-11-14. Status: selected for subsequent local implementation by Stage 7.0.
No frontend runtime, API, quota or deployment change is made by this ADR.

## Context

The owner requested Stage 7.0 of [the plan](../../milestone7_plan.md), authorizing
baseline and integration decisions while earlier acceptance gates remain open.
Flask owns all business rules and persistence. Next.js remains an API consumer.
[The baseline](../phase-7-stage-7.0.md) records actual contracts, versions and gaps.
Phase 6 category letters replace publisher imagery throughout this phase.

## Routes and URL state

| Web route | API dependencies | Order and initial size |
|---|---|---|
| `/` | `/stories`, `/articles`; category navigation | API story rank, 10 stories; newest publication first, 20 articles |
| `/categories/[slug]` | Exhaustive bounded category discovery; stories/articles with `category=slug` | Same 10/20 sections |
| `/tags/[slug]` | `/tags/{slug}`; stories/articles with `tag=slug` | Same 10/20 sections |
| `/stories/[id]` | `/stories/{id}?limit=20` | API chronological coverage, 20 members |
| `/publishers/[slug]` | `/publishers/{slug}`; `/articles?publisher=slug&limit=20` | Newest first; no publisher story filter exists |
| `/search` | `/search?q=...&category=...&publisher=...&limit=20`; publisher query suggestions | Frozen API search rank; 20 results |

All API paths above are under `/api/v1`. Navigation reads `/categories?limit=100`;
tags and publishers have direct slug resources, so do not scan their full lists to
resolve a page. Category lookup has no detail route: follow at most 10 pages of
100 rows, reject repeated cursors, and stop on exhausted `has_more`. Only complete
exhaustion proves a missing slug. A cap, timeout, bad/expired continuation or API
failure is an unavailable lookup, never a 404. No negative lookup cache is used.
This bounds lookup at 1,000 categories and makes oversized taxonomies an explicit
operational limitation; a future detail endpoint would require its own API work.
Navigation may offer a bounded subset without implying the taxonomy is exhausted.

Route slugs use the API's lowercase alphanumeric/hyphen grammar, length 1-100.
Story IDs are canonical positive decimal strings. v1 encodes IDs as JSON numbers
up to signed int64, beyond JavaScript precision: reject unsafe parsed numeric IDs
as contract errors, never round them or issue a request for a different ID. Current
MVP fixtures use safe integers. Supporting larger IDs needs a separate API contract
decision; generated types must not be hand-edited to hide the limitation.

Search accepts only `q`, `category`, `publisher` and its opaque `cursor` in the web
URL; page size is fixed at 20. Empty initial `/search` shows a form, makes no search
request and is not an API validation error. Submitted invalid queries show labelled
field feedback. Match NFC/trim and 2-200 code-point validation from ADR 0010; leave
query parsing/ranking to Flask. Autocomplete uses `/publishers?q=...&limit=10` with
350 ms debounce, cancellation and a single in-flight request. No suggestions before
two normalized code points. Never use query-mode discovery as slug existence proof.

Latest/coverage continuation uses a `cursor` URL parameter. Home/category/tag
`cursor` continues only latest articles; top stories remain their first section.
Story-list continuation, if offered, has independent client state. Filter changes
clear all cursors. No user-selectable sort is advertised. `since` stays an API-only
filter for this MVP. Unsupported/repeated web query keys receive validation
feedback; they are never forwarded indiscriminately. Load-more state caps at five
pages/100 rows, then offers restart. These are UI bounds, not changed API limits.

Pages have text titles/descriptions and canonical URLs from a configured trusted
site origin, never an untrusted Host header. Resource canonicals omit cursors;
search keeps normalized q/category/publisher and is noindex. Missing resources are
404/noindex. Error/loading pages do not publish fabricated news metadata. No image
Open Graph cards or remote fonts are required. Plain GET forms, navigation and the
first server-rendered page work without JavaScript; enhanced load more, autocomplete
and polling require it. Empty valid lists remain 200. Dependency errors are shown
as unavailable with retry guidance; partial section failure is visibly labelled.
API 429/503 honors Retry-After. Do not turn these into empty lists or notFound().

## API transport boundary

`src/lib/api/client.ts` becomes the browser-safe typed transport/operation entry
point, using generated `paths` query types and `components` response types (there
are currently no generated operation IDs). It accepts only known operation paths
and query allowlists, not arbitrary caller URLs. A separate `server.ts` imports
`server-only`, resolves API_INTERNAL_URL and wraps these operations with server
cache policy. Browser code uses the same client with a public base: same-origin
`/api/v1` in the ingress profile, and explicit NEXT_PUBLIC_API_URL for the separate
localhost development ports with exact API CORS. Secrets/internal URLs never pass
through client props, NEXT_PUBLIC variables or browser exports. No generic Next.js
API proxy, direct database or Redis access is added.

Use five-second transport timeouts, cancellation and structured problem handling.
No automatic retry in page render; user retry or scheduled bounded backoff handles
failure. Only retain validators with their matching body and variant; never JSON-
parse a 304. Initial client implementation may omit conditional requests entirely.
Safe URL encoding and response shape checks supplement, not replace, generated types.

## Cache matrix and tags

Frontend tags are sender tags, not Redis keys. `frontend_tags` maps `global` to
`articles`, forwards category/tag/publisher/story scopes and drops `categories`,
`tags`, `publishers`, `tag_dictionary`. There is no emitted `stories` tag. Use broad
`articles` coverage deliberately so lead/member/visibility changes invalidate list
and story representations even when they involve a different member's categories.

| Read | Tags for successful first-page envelope | Policy |
|---|---|---|
| Global article/story lists | `articles` | Guarded tagged cache |
| Category article/story lists | `articles`, `category:<slug>` | Guarded tagged cache |
| Tag article/story lists | `articles`, `tag:<slug>` | Guarded tagged cache |
| Publisher articles | `articles`, `publisher:<slug>` | Guarded tagged cache |
| Story detail first coverage page | `articles`, `story:<id>` | Guarded tagged cache |
| Category/tag/publisher discovery and detail | None | no-store: collection tags are not emitted |
| Search and publisher autocomplete | None | no-store in MVP: arbitrary query cardinality and shared quota |
| Every continuation page | None | no-store; respect original cursor/snapshot lifetime |
| Updates, health, errors, uncertain headers | None | no-store |

Discovery policy avoids inventing collection notifications. Future metadata writers
must still obey existing commit-only API invalidation. No frontend cache promises
to fix absent backend producers. Search and suggestions retain Flask's own bounded
response cache; frontend no-store does not turn off that backend cache.

The installed Next.js 16.4.3 `revalidateTag` declaration accepts a profile or
`{expire}` object. Receiver calls `revalidateTag(tag, {expire: 0})`: the next read
must block for refill, rather than serve stale data with the `max` profile.
`updateTag` is Server Action-only, unsuitable for this webhook. This agrees with
[official revalidateTag documentation](https://nextjs.org/docs/app/api-reference/functions/revalidateTag)
and the inspected local implementation. This is a decision, not a runtime proof.

Do not use a naked `next.revalidate=60` fetch as a hard freshness guarantee.
[Next.js fetch caching](https://nextjs.org/docs/app/api-reference/functions/fetch)
is independent of upstream representation age. Use a tagged `unstable_cache`
envelope around a no-store origin operation, with explicit successful-response
admission and an application deadline checked on **every** use outside the cache.
The envelope stores body, variant, receipt time and original deadline; framework
revalidation interval is at most 60 seconds. An expired envelope is never rendered:
bypass it with an awaited no-store origin read. Background revalidation and bypass
may overlap; deduplicate within a request, do not add unbounded retries. Fail closed
to an unavailable section when the origin fails after expiry; do not serve old data.
Cache callbacks throw on unsuccessful/uncertain responses so errors are not stored.

Compute remaining freshness conservatively from valid Cache-Control max-age minus
Age and upstream Date/Expires (earliest applicable deadline), subtract request
elapsed time and a one-second skew margin. Enforce at most 60 seconds original
news age and at most five seconds for story reads. No-store, missing/conflicting
headers, nonpositive remainder or clock uncertainty bypass admission. Header
parsing/age advancement and stale framework returns require regression tests in
7.1/7.7. Disabling caching is the safe fallback if these guarantees cannot be proven.
Keys include API origin, operation, canonical filters/limit and a policy revision;
never include secrets. Cached values do not contain request credentials.

Public news pages use request-time rendering (e.g. `connection()`), with no full
route/static HTML cache or nginx micro-cache. Browser HTML is no-store; browser API
requests explicitly use no-store to avoid layered extensions of age. Client router
prefetch is disabled on changing news navigation; an already open page remains a
reader snapshot until refresh. Stage 7.9 must verify actual production headers and
freshness behavior; `next dev` alone cannot establish it. Per-request cached data
must also be reused by metadata rendering to avoid duplicate origin requests.

## Quotas and polling

Keep Flask's 120/minute socket-IP news limit and shared 30/minute search/autocomplete
limit unchanged. All Next.js SSR misses aggregate on the frontend container IP;
cache hits reduce calls but do not create per-reader quotas. No forged forwarding
headers, IP rotation, secret bypass or automatic budget increases are allowed.
This is an explicit MVP capacity limit: uncached home renders use two news reads
plus discovery. Measure 429 frequency for concurrent cold renders in acceptance;
capacity beyond this limit needs a separate approved limiter/proxy design.
Direct same-origin browser requests also aggregate on the ingress proxy IP in the
planned topology because Flask ignores forwarded IP headers. Tests must retain this
fact, not accidentally treat a new proxy as a trusted client-IP source.

`/updates` accepts **only since**, so the banner is global on home/category/tag
pages and is labelled "N new headlines across all categories". There is no exact
category, publisher, tag or search result count. Keep the displayed baseline;
refreshing replaces lists and baseline together. Poll every 45 seconds while
visible (one in flight), stop hidden/unmounted, back off on failure/Retry-After;
add at most two seconds jitter. Thus healthy idle polling leaves time for the
60-second announcement target. This refines the earlier illustrative 60-second
interval, which left no network allowance. API polling always remains no-store.

## Receiver and exposure

Preserve exact sender UTF-8 bytes, X-Revalidation-Timestamp and
X-Revalidation-Signature; HMAC-SHA256 over ASCII timestamp + dot + body.
Accept POST application/json only, at most 32 KiB raw bytes, timestamps within
60 seconds past/future, and 1-100 unique tags. Use constant-time digest comparison
and reject malformed/duplicate header values. Match the sender's scope validator:
strings <=200 characters, no code points below 32; articles, categories, tags,
publishers, category/tag/publisher nonempty suffixes, and positive ASCII-digit
story suffixes. Reject global and tag_dictionary. Collection tags are accepted by
the sender validator but are not currently emitted: accepting them is not a claim
that discovery is refreshed. Duplicate delivery is idempotent; re-invalidating is
safe, no replay datastore is introduced. Invalid input never triggers invalidation.
Secrets require at least 32 non-placeholder characters and never enter logs.

Use a separate disposable ingress profile: only nginx publishes a loopback test
port; frontend, API, worker and dependencies remain private. Block `/internal` and
`/internal/*` externally with 403, including normalized/encoded path variants.
Allow internal worker -> frontend:3000/internal/revalidate. Preserve API CORS and
limiter rules. The existing direct-port dev profile is not the protected profile.
Keep delivery disabled until authentication and external denial pass together.
Production TLS/AWS and production activation remain outside Stage 7.0.

## Consequences and verification

The design trades higher origin traffic on expiry, uncached search/discovery and
conservative failures for bounded age and compatibility with existing sender tags.
It adds no Flask schema, migration, API type, dependency or security exception.
Future stages must demonstrate the cache wrapper in production mode; this ADR is
not proof that the framework already meets deadlines. Acceptance IDs, fixture and
resource budgets are in the baseline report. Owner phase sign-off, prior performance
failures and hosted CI remain separate gates.

## Stages 7.3-7.4 implementation checkpoint

[Page verification](../phase-7-stages-7.3-7.4.md) tracks the local implementation.
Request-scoped React cache shares metadata/page reads; API requests remain no-store.
SITE_URL configures the trusted canonical origin; absent configuration omits it,
invalid configuration fails metadata, and deployment must set the actual origin.
Next htmlLimitedBots matches every user agent so metadata resolves before streaming:
this preserves real missing-resource HTTP404 and initial canonical/robots metadata.
The tradeoff is waiting for bounded page/resource reads before the first response.
Server-rendered cursor links provide ordinary no-JavaScript coverage traversal;
interactive accumulated lists remain Stage7.6. Later refresh and acceptance gates
remain pending. See [generateMetadata](https://nextjs.org/docs/app/api-reference/functions/generate-metadata)
and [connection](https://nextjs.org/docs/app/api-reference/functions/connection)
for the framework APIs; installed Next16.4.3 is the tested implementation target.

The root loading.tsx streaming boundary is removed in Stages 7.3-7.4: production
HTML regression checks showed longer coverage pages arriving in hidden Suspense
containers requiring JavaScript to reveal them. Request-time news pages now wait
for their full server content; the reusable LoadingState remains available for
future interactive pagination. Visible initial response text is checked separately
from script payloads and hidden containers. This preserves the required no-JavaScript
journey at the cost of showing no route fallback during a cold server read.

The installed framework still fails visible no-JavaScript dynamic404 error views:
HTTP status/noindex are correct, but the error shell contains only hydration data.
The production smoke retains four failing cases and exits nonzero. This is a known
acceptance gap, not an exception to the no-JavaScript goal; details and follow-up
are in the stage report. Successful coverage pages pass the visibility check.

## Owner update: visual modernization and outbound branding

On 2026-11-15, [ADR 0013](0013-modern-ui-and-branded-publisher-handoff.md) adds
Stages 7.4a-7.4b before 7.5. It supersedes the direct web headline-link presentation
with an ID-resolved NaijaNews-branded handoff, preserving v1 article.url, typed API
boundaries, quotas and safe text/no-image rules. Runtime links have not changed;
future advertising remains inactive. All earlier acceptance limitations remain.
