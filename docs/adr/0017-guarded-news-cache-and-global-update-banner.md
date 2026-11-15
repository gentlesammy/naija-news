# ADR 0017: Guarded news caching, signed refresh and global update checks

Date: 2026-11-15. Status: implemented locally for Stages 7.7–7.8.
Extends [ADR 0012](0012-public-frontend-integration.md); deployment and delivery
activation remain gated by Stage 7.9. Earlier executed stage evidence is unchanged.

## Cache and authentication decisions

Flask remains the only business API. Server reads of first-page articles, ranked
stories and story coverage use a tagged Next.js `unstable_cache` envelope around
the existing typed, credential-free, no-store transport. The envelope retains the
body and original API receipt/deadline. Its key includes a policy revision, internal
origin, operation, canonical filters, path and limit. Request-scoped React cache
still shares reads between metadata and page rendering.

| Read | Tags | Framework interval / maximum original age |
|---|---|---|
| Global first-page articles | articles | 60 seconds |
| Category/tag/publisher articles | articles and category:slug / tag:slug / publisher:slug | 60 seconds |
| Global/category/tag ranked stories | articles, plus the requested category/tag | 5 seconds |
| First-page story coverage | articles and story:id | 5 seconds |
| Discovery/details, handoff article, search/autocomplete, continuations, updates | None; no-store | No frontend admission |

API headers must pass the existing conservative freshness parser: public
max-age, valid Age/Date/Expires, earliest original deadline, elapsed request time
and one-second skew margin. Every use checks that deadline outside the framework
cache. Expired or backwards-clock envelopes require an awaited origin read;
origin failure renders an unavailable section rather than stale news. Uncertain
successes are returned directly from that one origin read but are never stored.
Errors and wrong-story identities throw before admission. Bounded framework TTLs
are a fallback, not a substitute for the original deadline check.

The installed Next 16.4.3 implementation and [official revalidateTag reference](https://nextjs.org/docs/app/api-reference/functions/revalidateTag)
support `revalidateTag(tag, { expire: 0 })` in a Route Handler. This expires data
immediately for a blocking next read; the `max` profile would allow stale content.
The [unstable_cache reference](https://nextjs.org/docs/app/api-reference/functions/unstable_cache)
and installed implementation permit stale framework returns, hence the independent
deadline guard. The production fixture runner verifies actual cache reuse and
blocking invalidation; mocked cache tests alone are insufficient evidence.

The Node-only POST receiver authenticates the actual Python sender headers,
X-Revalidation-Timestamp and X-Revalidation-Signature. HMAC-SHA256 covers ASCII
timestamp, a dot and unmodified body bytes; equal-length digests use timingSafeEqual.
Integer Unix timestamps outside the inclusive 60-second past/future window fail.
The signature format rejects combined duplicate header values. A server-only
REVALIDATION_SECRET must contain at least 32 code points and not start with change-me.
It is never forwarded, rendered or logged. Placeholder/missing configuration fails
closed with 503/Retry-After 5.

Only application/json UTF-8, up to 32 KiB, is accepted. Streaming size checks and
a five-second read deadline work without Content-Length; encoding, invalid UTF-8,
length mismatch and BOM/JSON errors fail before effects. Payloads contain only a
tags array, with 1–100 unique strings. Scope grammar matches Python, including its
200-code-point bound, nonempty category/tag/publisher suffixes, positive ASCII
story digits and rejection of global/tag_dictionary. Unpaired UTF-16 surrogates
are rejected because the Python sender cannot UTF-8 encode them. Actual cache tags
use bounded ASCII API slugs/IDs, within Next's tag-size limit. Collection tags are
accepted for protocol compatibility but discovery stays uncached because current
writers do not emit collection notifications.

Validate the entire batch before invalidating. Duplicate authenticated deliveries
may re-invalidate safely; no replay datastore or additional write authority exists.
A partial infrastructure failure returns 503 so the sender can retry idempotently.
Unsupported HTTP methods return 405/Allow POST. Responses expose no input or
configuration. The development frontend port is not an ingress security boundary.
Backend delivery remains disabled pending receiver plus external denial proof.

## Banner and navigation decisions

Only home/category/tag feeds mount update checks when their article section loads.
The API accepts since only, so counts explicitly say “across all categories.” No
scoped promise is made for category/tag filters, publisher, search or coverage.
Use the rendered article meta.updates_version; an omitted version explicitly starts
with since=initial. Only that initial response may establish a baseline. Subsequent
versions never advance the displayed-feed baseline and load-more cannot change it.

One poll runs every 45 seconds plus 0–2 seconds jitter while visible. The existing
five-second transport timeout leaves healthy announcement time below 60 seconds.
Visibility changes cancel timers and abort obsolete requests; generations reject
late responses. Resume sends at most one due request, with no missed-interval loop
or faster repeated starts. Unmount/navigation cleans up the owned work. Transient
failures use exponential intervals, capped at 12 minutes before Retry-After; larger
Retry-After and the existing shared public-read cooldown take precedence. The
backend's shared socket-IP quotas remain authoritative and unchanged.

Invalid/expired versions or uncertain contracts halt checking. An explicit Restart
update checks obtains since=initial, then requires full feed navigation rather than
silently adopting a new history over old rows. A failed recovery requires another
explicit retry after cooldown. Counts/notices use a polite atomic live region and
never move focus or insert/reorder reports.

Refresh headlines is an ordinary document link to the current feed's cursor-free
base. It replaces both server sections, accumulated client pages and the rendered
baseline together; it does not merely refresh one client list. It works without
JavaScript, including on the first page. Modified clicks retain the current tab's
checks. Navigation respects the same guarded cache/webhook deadlines; clicking is
not a new public cache-purge capability. If delivery is delayed, the next view may
retain a still-fresh representation with its matching baseline until expiration.

## Consequences and remaining gates

No API/schema/migration, dependency, image, tracking or database change is required.
Compose passes the existing secret only to the server receiver; it does not enable
the sender. Current cross-process acceptance verifies Python-signed HTTP and real
Next caching against owned fixtures. Normal commit/dispatcher timing, protected
ingress, browser/assistive review, earlier 404/performance/security findings, hosted
CI and owner phase acceptance remain separate gates. See the
[verification report](../phase-7-stages-7.7-7.8.md) for actual results.
