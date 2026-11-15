# ADR 0014: News-wire presentation and reading density

Date: 2026-11-15. Status: implemented locally in Stage 7.4c; browser visual
acceptance remains pending. [Verification](../phase-7-stage-7.4c.md) records results.

## Context

The owner revised AGENTS.md to require a high-density editorial news wire instead
of the 7.4a card/featured-panel presentation. Architecture section 11 incorporates
that revision; 7.4c is separate work before search. Earlier milestone descriptions,
ADRs and verification snapshots remain historical records. This decision replaces
ADR 0013's visual choices while preserving its public article handoff behavior.

## Decision

Use flat headline/cluster rows and crisp 1px separators with the owner palette:
newsprint/white, unread ink, muted visited/metadata text and editorial green.
Remove elevated cards, shadows, promotional hero panels and decorative live dots.
Red remains an unused breaking-alert token until actual editorial data supports it;
no live/breaking status is inferred. Keep original NN branding and the Phase 6
category-letter colour/selection contract.

Bundle Plus Jakarta Sans's original variable TTF and SIL OFL licence locally.
[Font provenance](../../frontend/public/fonts/plus-jakarta-sans/source.json) pins
upstream revision and byte hashes. No package/dependency change or remote font
request is needed. Preload one local font; font-display optional avoids a late
font swap after fallback is displayed. CLS remains a measurement gate, not a
claim proved by these settings. Counters and semantic WAT times use tabular-nums.

The horizontal topic bar consumes the category data already read for each page.
It includes the existing Top stories anchor; additional editorial examples do not
create slugs, tags or categories. Other-outlet identities come from the story-list
response; they link to publisher headline pages. Individual report headlines stay
on paginated story coverage. Do not add per-cluster coverage reads or fake counts.

FeedDensity is a small client wrapper around server-rendered children. Server HTML
uses Cosy spacing and a non-interactive density label. useSyncExternalStore supplies
a matching hydration snapshot; only then are native Compact/Cosy/Comfortable
buttons rendered, with aria-pressed and stable focus. They change only a scoped
CSS spacing variable and retain the same child nodes. Selection belongs to the
mounted feed and resets on a fresh mount; no cookies, storage, browsing-history
collection, analytics or API reads are introduced. Visited styling uses CSS only.
The handoff has no feed-density control because it contains one destination.

Keep Flask/API-first access, generated API contracts, server-only origins, ranked
order, cursors, eligibility and cache/quota rules. 7.4b's ID resolution, two visible
seconds, same-tab Continue/Stop, timer cleanup/visibility/staleness/Back behavior
and protective headers remain covered by existing tests. Advertising stays
inactive/collapsed. No backend, migration, taxonomy seed or refresh activation ships.

## Evidence and limits

New populated fixtures/previews and HTTP evidence live under stage7.4c; earlier
artifacts are not overwritten. The offline preview embeds the trusted local font
and renders static examples of all densities without enabling scripts or automatic
handoffs. It is not a passing browser interaction or dynamic404 response.

Component tests verify server defaults, hydration, density focus/identity,
source/topic data, exact palette/flat CSS and font provenance. Existing handoff
and route/read tests remain. Production HTTP checks retain request counts and
five failing dynamic404 views, and byte-verify the served font. Windows browser
sandbox startup fails; viewport/zoom/visual keyboard review, axe/Lighthouse and
later full acceptance remain pending alongside prior security/performance and
hosted/owner gates. Next implementation is 7.5 search.
