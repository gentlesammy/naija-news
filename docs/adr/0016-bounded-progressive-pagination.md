# ADR 0016: Bounded progressive pagination

Date: 2026-11-15. Status: implemented locally in Stage 7.6; browser and formal
acceptance remain pending. [Verification](../phase-7-stage-7.6.md) records results.

## Context

Public feeds, search and story coverage already render API-backed initial pages
and native cursor links. Stage 7.6 adds explicit load-more behavior without moving
ranking, eligibility, cursor validation or snapshot ownership out of Flask.
The owner also requires bounded memory, no publisher images and preservation of
executed milestone descriptions and historical evidence.

## Decision

ProgressiveList is a client boundary around a typed initial public page. The same
headline/story components render on the server and after hydration. Initial HTML
contains ordinary Next page/Back links; the Load more button appears only after
matching hydration and only for a list that can initially continue. No client
request occurs on mount or through automatic scrolling. Search remains a native
explicit-submit GET form, rather than adding article requests per keystroke.

Each list has an endpoint/filter/story-bound scope from generated API types.
The shared client calls only fixed articles/stories/story/search operations,
using unconditional no-store reads and AbortSignal. Coverage validates the returned
story ID and every member's story_id. Opaque tokens are passed unchanged, never
decoded/re-signed or substituted across endpoints.

Home/category/tag feeds use cursor for latest articles and stories_cursor for
ranked stories in frontend URLs. The latter maps to cursor on the stories API;
no REST schema change is involved. Each native continuation preserves the other
section's server URL cursor. Publisher/coverage routes remain cursor-only and
search keeps q/category/publisher/cursor. Metadata/page share primitive request
cache arguments; no per-row reads are added.

The initial scope/cursor/next token, server timestamp and seed IDs identify the
client traversal. A changed seed/filter/navigation remounts its state and aborts
old work; late results are ignored through a generation guard. Density re-renders
do not reset it. Appends deduplicate by stable ID, preserve existing node/data
identity and API order, and never refetch the first page to auto-insert arrivals.
New server seeds replace old retained pages, rather than merging ranked snapshots.

Retain at most five API pages, 100 articles or 50 stories per list, including the
initial page. Duplicate/empty pages still consume a page slot. Reject an append
that would exceed the item bound as a whole: do not evict old focused rows or
truncate the incoming page. Ordinary Next page continues in a fresh bounded view
using the unconsumed cursor. It remains the same API traversal if the token is
still valid; that link does not promise a new snapshot or renew expiry.

An in-flight ref blocks rapid duplicate requests before React renders. The native
Next link also blocks duplicate continuation during loading/cooldown; Back/restart
navigation cancels pending work. Load more remains mounted/focusable with
aria-disabled after loading, end, expiry or bound states. Only explicit user
actions move focus through ordinary navigation. A separate polite atomic status
region announces loading, additions, errors and limits outside the busy rows.

Invalid/expired/repeated cursor sequences, uncertain contracts and missing resources
stop enhancement and offer an explicit first-page restart while retaining displayed
reports. Never silently fetch a new first page or append it to old results.
Transient errors allow a user retry with the same unconsumed token. 429/503 retain
Retry-After guidance and a shared public-read cooldown; query backoff also covers
search/autocomplete. Expiry enables a manual retry only. Timers/requests are cleared
on unmount. Browser gates are UX pacing, not replacements for backend socket quotas;
no worker-local limiter fallback or forwarding-header bypass exists.

No storage, tracking, new dependency, image, API schema, migration, polling/banner,
tagged cache or refresh activation is introduced. API article.url and the branded
ID-resolved publisher handoff remain unchanged. Native navigation starts a new
server view and does not retain other lists' in-memory accumulated pages; it
preserves their server URL cursors only.

## Verification and operational limits

Tests exercise races, late responses, scoped filters, deduplication, first-page
arrivals, native SSR, coverage identity, retry/backoff, bounds, focus and cleanup.
Production HTTP fixtures verify independent cursors and existing no-script flows.
Browser startup still fails in the Windows sandbox; visual/assistive/zoom review
and the five inherited dynamic404 cases remain open.

A full test run hit worker-startup timeouts under host memory pressure. The
frontend Vitest configuration now uses one worker without file parallelism.
All files must pass in that bounded run; a worker that never started is not a pass.
Builds and fixture processes remain separate; no unrelated host processes or
development data are removed. The frontend may be paused temporarily during
heavy checks, then restored. Deployment migrations and earlier security/
performance/hosted/owner gates remain separately tracked. Next is 7.7.
