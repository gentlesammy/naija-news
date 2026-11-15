# ADR 0013: Modern public UI and branded publisher handoff

Date: 2026-11-15. Status: Stages 7.4a and 7.4b are implemented locally; browser
acceptance and dynamic no-JavaScript 404 visibility remain pending.

## Context and current phase

The owner requested a more modern UI before the next implementation stage and a
brief NaijaNews-branded page before opening each publisher article, with room for
advertising later. We are in Phase 7: Stages 7.0-7.4 are implemented locally; full
acceptance is pending. Insert 7.4a (visual modernization) and 7.4b (branded handoff)
before 7.5 (search), retaining the existing later stage numbers and open gates.

This explicitly revises the earlier web direct-link design in architecture section 11
and ADR 0012. Flask remains the business API, and v1 article.url remains the actual
publisher URL for web/mobile clients. No API schema, migration or ad provider is added by this decision. Runtime
implementation was subsequently authorized and is recorded below.

## NewsNow review and limits

On 2026-11-15, the [NewsNow homepage](https://www.newsnow.co.uk/h/) exposed headline
links through c.newsnow.co.uk. A sampled [click-through page](https://c.newsnow.co.uk/A/1329815819?-461%3A2192=)
returned HTTP 200 HTML titled "NewsNow: Loading story...", with branding/promotion
assets and an inline clickthroughConfig containing a publisher destination,
delay 1000, delayNotLoading 5000 and manualRedirect:false. This confirms a branded
intermediate document, not a direct headline-to-publisher HTTP redirect alone.
The browser connector failed Windows sandbox startup; the page's actual visible
wait time and behavior across devices/experiments were not measured. The HTML
configuration is evidence of the pattern, not a promised universal NewsNow timing.
No NewsNow logo, image, script, stylesheet or promotion creative will be copied.

## Visual modernization (7.4a)

Adopt a distinctive NaijaNews design with an original wordmark/mark, clear editorial
hierarchy, readable headline density and a restrained deep-green/neutral direction.
Create reusable typography, spacing, colour, border, focus and elevation tokens.
Use prominent lead stories, compact latest-headline rows, category navigation and
clear publisher/time/coverage labels. Desktop may use two columns; small screens
use one readable column. Preserve the Phase 6 category-letter visuals and safe text.
No publisher photographs, image proxy or remote media pipeline returns.

Apply the same design to all five implemented route families, including coverage,
empty, unavailable, validation and not-found views. Build with populated fixture
content and long/Unicode titles, not only the empty development database. Supply
phone/tablet/desktop previews and review keyboard, focus, zoom and contrast. Search
will reuse these components in 7.5; do not add inert search controls before it exists.

## Branded article journey (7.4b)

1. A headline opens `/out/<article-id>` in a new tab with
   `target="_blank" rel="noopener noreferrer"`; the news list stays open.
2. The handoff server resolves the ID using the existing typed `GET
   /api/v1/articles/{id}` client operation with no-store. It shows the original
   NaijaNews wordmark/mark, the selected headline, publisher name and destination
   hostname. Publisher websites themselves remain ordinary direct website links.
3. Propose a two-second visible branding transition, followed by navigation to the
   validated publisher URL in that already-opened tab. Mark this a NaijaNews choice,
   not a copied NewsNow timing. Start timing only after branding is rendered/visible;
   pause when hidden and clean up timers on unmount. Do not move focus or announce
   every countdown tick. A visible "Continue now" link is available immediately,
   together with a control to stop automatic navigation.
4. Use location.replace for automatic onward navigation to avoid a Back-button
   redirect loop. The Continue link uses the same tab (the explicit exception to
   the outer new-tab article-link convention), with noreferrer/noopener retained.
   Without JavaScript the rendered branding/destination and ordinary Continue link
   still work; do not force a timed meta-refresh that cannot be cancelled.
5. Missing/hidden articles, unsafe/precision-losing IDs, invalid responses and API
   failures produce a visible error/retry state with no automatic redirect. Handle
   429/Retry-After and 503; do not bypass existing quotas. On restored/stale handoffs,
   revalidate the article before resuming automatic navigation; do not restart an
   advertising/countdown loop merely because the user presses Back.

The handoff is no-store and noindex, omitted from sitemaps, with no-referrer policy.
Resolve destinations only from public article data: never accept url/next/returnTo
or another arbitrary destination query parameter. Validate HTTP(S) and reject
credentials/unsafe schemes using the shared URL checks. Never fetch the publisher's
page through Flask/Next, frame its article, or weaken the ingestion SSRF guard.
Do not cache a hidden/deactivated article's destination in a long-lived redirect.

All article headline surfaces must agree: latest rows, top-story leads, story page
lead/coverage and later search results. Implement one shared article-href helper so
future surfaces do not accidentally skip the handoff. The API's raw URL stays intact;
web presentation owns this optional intermediate journey, not mobile or ingestion.
The extra public article lookup counts toward the existing socket-IP quota, including
shared frontend/proxy traffic. Measure failures rather than changing limits here.

## Future advertising boundary

Build an optional, clearly labelled advertising-slot interface into the handoff
layout; keep it inactive and collapsed until a real campaign integration exists.
A future visible slot must reserve its dimensions. Ad loading/failure/ad blockers
must not prevent Continue or extend the wait indefinitely. Do not add an ad SDK,
tracking, billing, ad-serving endpoint, audience profile or paid campaign now.

The initial two-second transition is fixed product behavior, not an operator setting.
Future configurable campaigns, enablement and dwell settings belong in database
operational settings with the Phase 8b dashboard's permissions and audit protocol;
do not scatter ad switches in environment variables or source constants. A proposed
five-second maximum enforced as a UI quality bound limits any future visible delay;
Continue remains immediate. The later advertising implementation must explicitly
review that UX and its performance impact before enabling delivery.

## Verification and rollout

7.4a requires populated visual fixtures at 360/768/1440px, 200% zoom, AA contrast,
keyboard navigation and the existing frontend checks. 7.4b adds fake-clock tests for
continue/cancel/hidden/unmount/Back behavior, malicious destination parameters,
resource eligibility/failure states, and all headline surfaces. Production-mode
HTTP checks verify no-store/noindex/no-referrer and visible branding/manual Continue
without scripts; browser checks verify the visible transition and final destination.
Tests use local fixture publishers and never request live publisher pages.

Preserve the existing dynamic404-without-JavaScript failure ledger and sandbox
visual-review blocker. Do not call missing handoff views or visual review passed
without evidence. Hosted CI/no remote, earlier performance failures and owner
sign-off remain open. Advertising remains inactive; the authorized runtime journey is recorded below.

## Stage 7.4a implementation checkpoint

The owner subsequently authorized 7.4a implementation. [Verification and previews](../phase-7-stage-7.4a.md)
record the original NN mark/wordmark, green/ivory tokens, responsive editorial
layouts and component/state modernization. Source/API eligibility, counts and
article URLs are preserved. Working headline anchors replace the inactive Search
navigation until 7.5. Populated offline fixtures and contrast/markup tests supplement,
but do not replace, pending browser visual/zoom review. Handoff/advertising runtime
work remains 7.4b/future scope; no redirect has been introduced here.

## Stage 7.4b implementation checkpoint

[Verification](../phase-7-stage-7.4b.md) records the ID-only public article lookup,
shared headline helper, painted/visible two-second transition and immediate
same-tab Continue. Stop retains keyboard focus. Hidden time does not count;
unmount/manual continuation/pagehide cancel timers. Back/forward and persisted
pageshow never resume automatic navigation, so restored pages cannot automatically
reuse stale destinations or replay the journey; an ordinary fresh request resolves
the article again. A 60-second document-age guard also stops automatic continuation
after delayed hydration or a long hidden interval; clock uncertainty fails toward
manual continuation. No automatic resume/revalidate endpoint is needed while that
behavior remains disabled.

The route rejects all query parameters and checks API response identity. Headers
and metadata supply no-store/noindex/no-referrer, with no sitemap entry or publisher
fetch. The optional ad component has no runtime content, reserves dimensions only
when future reviewed content is supplied, and cannot control the continuation timer.
The two-second product timing is bounded by the five-second UI quality cap; no
campaign setting, provider or tracking is enabled. Browser sandbox startup fails;
production HTTP retains five visible-404 failures, including missing handoffs.
