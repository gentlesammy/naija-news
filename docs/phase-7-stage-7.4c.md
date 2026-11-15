# Stage 7.4c - News-wire UI revision

Date: 2026-11-15. Base: `7053f7a` plus this uncommitted implementation.
Implementation is local; browser visual and formal phase acceptance remain pending.
[ADR 0014](adr/0014-news-wire-ui-and-reading-density.md) records design choices.
Executed stage sections and previous verification artifacts are unchanged.

## Delivered

- Flat, compact headline and story-cluster rows replace rounded cards, the featured
  panel, drop shadows and the large promotional introduction. Home/category/tag,
  publisher/story, handoff and page states share the news-wire design. Desktop uses
  two feed columns and smaller viewports one; DOM/API order remains unchanged.
- Exact owner interface colours: newsprint `#FAF9F6`, white, ink `#111827`, metadata/
  visited `#6B7280`, green `#006B3F` and reserved red `#B91C1C`. Actual normal-text
  colour pairs pass AA checks, including muted text on newsprint. Red is not used
  to invent breaking or outage badges. No decorative live indicator remains.
- Locally hosted Plus Jakarta Sans variable font (176,288 bytes), original OFL
  licence and [pinned provenance](../frontend/public/fonts/plus-jakarta-sans/source.json).
  One local preload and font-display optional; headline line-height 1.35. Times and
  counters use tabular-nums. No remote font, new package or lockfile change.
- A horizontally scrollable, focusable topic navigation uses already-resolved public
  categories, actual slugs and the working Top stories anchor. NPFL/Super Eagles
  and other suggested labels are not manufactured without real editorial data.
- Compact/Cosy/Comfortable native buttons affect row padding only, with aria-pressed
  and stable keyboard focus. Cosy is the server/no-JavaScript default. Controls
  appear after a matching hydration snapshot; server HTML has a static density label.
  The same rows/links retain identity and order. Preferences last for that mounted
  feed only; no storage, cookies, history collection, tracking or API calls.
- Clusters show indented, bounded other-outlet publisher identities and inline tags.
  They do not fabricate extra report titles or infer total counts from a partial
  preview. Compare links retain paginated coverage; no initial per-cluster reads.
- Original branding and Phase 6 icons/colours, safe text, semantic WAT times, cursor
  URLs, source attribution and ID-based handoff are preserved. Advertising stays
  inactive. No publisher images, backend/schema/DB/migration/quota/cache changes.

## Review artifacts

Open the [populated offline review](evidence/phase7/stage7.4c/preview/index.html).
It includes home/category/tag/publisher/story/handoff, empty/outage/invalid/missing/
loading/long Unicode views and separate Compact/Comfortable examples; normal feed
examples are Cosy. These are 14 self-contained pages plus an index. Their built CSS
embeds the trusted local font, with no external assets or scripts. One iframe loads
at a time, with native 360/768/1440px controls and instructions for manual 200% zoom.
Density examples are static component renders; interaction is tested separately.

No fixture enters a live loader or database. Handoff Continue is manual in the
offline review; no automatic navigation runs. The missing example previews its
component only and cannot pass the framework's failing no-JavaScript 404 case.

[Production HTTP evidence](evidence/phase7/stage7.4c/http-smoke.json) records actual
statuses/headers/API paths, current source/font hashes and the local font response.
All original 7.4a/7.4b evidence remains committed and unchanged.

## Verification

| Check | Actual result |
|---|---|
| Targeted UI/handoff tests | 59 passed in five files; 18.90s |
| Full frontend suite | 194 passed in 15 files; zero failures/skips; 39.42s |
| New 7.4c tests | Nine: SSR default/no inert controls, spacing/identity/focus/no requests or storage, hydration, actual topics, source identity/dedup/counts, absent sources, compact intro, CSS contract, font/license hashes |
| Lint / strict TypeScript / formatting / contract check | Passed |
| Production build | Next 16.4.3 passed; all six public route families remain dynamic |
| Production HTTP | 26 page cases completed: 21 pass, five inherited visible-404 failures; runner exits 1; 45 coverage reports and original API request counts preserved |
| Local font HTTP | HTTP 200; 176,288 bytes exactly match the pinned asset |
| Offline preview | 14 pages plus index generated; font embedded; no scripts/images/remote assets |
| Browser viewport/zoom/visual keyboard review | Pending: helper_sandbox_lock_failed / SetNamedSecurityInfoW error 5 before browser startup |
| Backend / aggregate CI / dependency audit | Not rerun: no backend or dependency change. Earlier moderate minimatch advisory, performance/404/browser/hosted/owner gates remain open |

The first HTTP check expected contiguous text in a streamed React paragraph.
React emits a comment boundary between the label and Cosy; the visible-text parser
inserted extra whitespace. The check now normalizes visible whitespace, preserving
the requirement that the density default is actually visible without scripts.
The rerun records the five real inherited failures rather than discarding them.

Reproduce from frontend:

```powershell
corepack pnpm lint
corepack pnpm typecheck
corepack pnpm format:check
corepack pnpm contracts:check
corepack pnpm test
corepack pnpm build
corepack pnpm preview:ui 7.4c
```

From the repository root:

```powershell
python infra/scripts/smoke-frontend-pages.py --stage 7.4c
python -m ruff check infra/scripts/smoke-frontend-pages.py
python -m ruff format --check infra/scripts/smoke-frontend-pages.py
```

The HTTP runner owns a loopback fixture API and temporary production Next process;
it stops both in finally. Fixture publisher destinations are never requested.
No PostgreSQL/Redis fixture, live ingestion or development data loading is used.

## Rollout and remaining work

The development frontend image was rebuilt to include the public font assets;
only src is bind-mounted. Cached dependencies were reused with the frozen lockfile.
Only frontend was recreated; API/workers/beat/databases and volumes were untouched.
Live HTTP checks pass for the no-store homepage/Cosy default, compiled news-wire
CSS, byte-exact font delivery and invalid-handoff safety headers without Continue.
Reproduce with docker compose build frontend, then docker compose up -d --no-deps
frontend. No image/container/volume pruning, migration, seed or Git commit occurred.

P7-19 through P7-21 have implementation and local component/HTTP evidence; manual
responsive/zoom/assistive review is pending. Five dynamic404 responses still lack
a visible no-JavaScript error shell despite correct status/noindex. Browser
connection failed before startup; no screenshots, Lighthouse/axe scores, measured
CLS or visual acceptance are claimed. No full make ci/hosted run or phase sign-off
is claimed. Prior acceptance findings remain open. Next implementation is 7.5 search.
