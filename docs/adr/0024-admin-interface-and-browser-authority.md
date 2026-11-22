# ADR 0024 — Admin interface and browser authority

- Status: Accepted locally
- Related: [Phase 8a plan](../../milestone8a_plan.md), [ADR 0022](0022-admin-authentication-and-account-lifecycle.md), [ADR 0023](0023-admin-notification-delivery.md)

## Decision

Next.js serves the admin layouts and inert entry pages. The browser first reads
`/api/v1/admin/auth/me` over the same origin. Flask supplies permissions and
the step-up deadline. The Next server renders a generic loading state for
protected sections. It has no admin cookie reader or loader that serializes an
identity or account list into HTML or React Server Component payloads. Public
pages share their own layout and retain their existing addresses.

Use the shared frontend transport for fixed admin operations and separate
OpenAPI-derived types and response rules. Admin fetches carry same-origin
credentials and reject redirects. Admin writes retain the exact browser Origin
by assigning the `origin` request referrer policy with an empty referrer, which
suppresses Referer. Documents and reads use `no-referrer`. CSRF lives in a
client-instance closure and refreshes from Flask. Clear it on navigation and
successful credential changes. Browser storage, telemetry, public caches, and
server-rendered data carry no admin proof or account payload.
[Fetch Standard §3.2](https://fetch.spec.whatwg.org/#origin-header)

The proxy sets a fresh CSP nonce on both the request to Next.js and the response
to the browser. The dynamic admin layout uses Next's request nonce propagation
for the framework scripts. The document permits strict-dynamic scripts, its
own styles and assets, and same-origin requests. It disallows framing and
caching and asks crawlers to omit the pages. Admin links load a new document so
the nonce and the API session check are new for each section.
[Next.js CSP guide](https://nextjs.org/docs/app/guides/content-security-policy)

Use bounded, server-issued list cursors. Confirm target and impact in a native
dialog. Immediately before owner mutations, re-read Flask identity, check
permission and fresh step-up, and re-read the selected record using the active
list cursor or session list. Flask rechecks authorization inside its existing
transactional write guards. Cancellation sends no mutation. A rejected or
uncertain operation discards the prepared action and any stale private view.
The operator explicitly checks the current session before preparing a new
action.

Entry and recovery forms clear submitted secret inputs immediately. Display
setup keys and newly issued codes transiently in the document. An emailed
invitation fragment is captured in memory and removed from the history entry
before use. Setup and recovery tokens from operator and owner flows can also be
entered by hand.

## Verification boundary

Production Next.js and Chromium verify rendering, actual request headers, CSP,
interaction, and accessibility with synthetic accounts. Flask integration tests
exercise the actual authority and transaction guards with disposable services.
Stage 8a.11 joins the two through isolated HTTPS and Stage 8a.12 completes the
human assistive and independent security review.
