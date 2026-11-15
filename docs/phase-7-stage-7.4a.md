# Stage 7.4a - Modern public UI

Date: 2026-11-15. Base: `96af00db302fec5d98781889f7ac9fe8d094b20f` plus the
previously authorized, uncommitted UI/handoff planning documents. The owner asked
for implementation of 7.4a only. [ADR 0013](adr/0013-modern-ui-and-branded-publisher-handoff.md)
controls the design direction. Local visual implementation is delivered; browser
visual/zoom and formal phase acceptance remain pending.

## What changed

- Original asset-free NN mark and NaijaNews wordmark, reusable through Brand and
  BrandMark components. The masthead and footer share the identity; informative
  standalone marks can expose their label while decorative duplicates stay hidden.
- A green/ivory design system with shared colour, spacing, typography, radius,
  focus and shadow tokens. System sans-serif body text and editorial serif titles
  require no external font downloads. CSS geometry supplies decorative details.
- A prominent first story, a responsive grid of coverage cards and a compact latest
  column on desktop. Mobile preserves one reading column and the same DOM/API order.
  Top stories retain API ranking; counts show actual publisher_count/page sizes.
- Category topic pills, original page introductions, publisher attribution, WAT
  times, topic chips, visible source-link indicators and clearer pagination actions.
  Story coverage and publisher pages share the design. No publisher images or SVG,
  canvas, image-processing/storage services or new dependencies are introduced.
- Empty, unavailable, loading, validation and not-found components now match the
  visual system. The reusable loading component stays separate from the root route;
  the previously removed streaming boundary is not reintroduced.
- Primary navigation uses working Home, Top stories and Latest headlines links.
  The inactive Search link is removed until 7.5 supplies the route; no inert search
  input, advertisement or fake live status is presented.

No Flask code/query, public schema/generated API contract, migration, cursor
binding, quota, API transport or cache policy changes. Headline links still open
publishers directly with existing safety attributes. Branded handoff behavior,
countdowns and advertising remain 7.4b/future work. Fixtures are not production news.

## Populated review preview

Open the [offline design review](evidence/phase7/stage7.4a/preview/index.html).
It contains 11 self-contained pages rendered from the actual components and built
production CSS: home, category, tag, publisher, story, empty, unavailable, invalid
request, not-found component, loading component and long Unicode title. Select
360/768/1440px with native radio controls; manual browser zoom can be set to 200%.
One iframe is loaded at a time to limit memory. The index is labelled fixture-only,
and no database mutation or live publisher request is involved.

The not-found preview renders the component directly. It does not demonstrate that
Next.js's dynamic404 response works without scripts; that existing failure is still
retained in the separate HTTP evidence. Viewport selectors are review tools, not a
claim that browser layout/zoom testing passed.

Generate the preview after the production build, from frontend:

```powershell
corepack pnpm install --frozen-lockfile
corepack pnpm build
corepack pnpm preview:ui
```

The generator compiles only trusted local component source and injects typed fixture
props; it does not call server reads. Its server-only stub applies solely to this
offline generator. The real application keeps the server-only origin boundary.
The app never imports the design-fixtures.test-support module or preview script.

## Verification

| Check | Actual result |
|---|---|
| Frontend tests | 148 passed in 12 files; zero failures/skips; 75.85s final full run |
| ESLint / strict TypeScript / formatting | Passed |
| Frozen offline install | Pinned pnpm 9.12.2; unchanged lockfile and dependency versions |
| Contract check | Passed; existing OpenAPI, schema.d.ts and response-contract.json unchanged |
| Production build | Next 16.4.3 passed; all five public page families remain dynamic |
| Populated previews | 11 self-contained pages generated with production CSS; no external styles/fonts/assets |
| Declared colour pairs | AA text contrast>=4.5 for ink/paper, muted/surface, muted/soft, green/surface, white/forest, mint/forest and green/paper; existing icon palette contrast tests retained |
| Production HTTP fixture smoke | 14 cases completed; 10 pass and four inherited dynamic404 visibility failures; runner exits 1; 45 visible coverage reports; per-request read reuse preserved |
| Live frontend | Recreated only frontend from its existing image/current source bind; HTTP 200 with new branding, actual empty-news states and compiled theme CSS |
| Audit | 605 dependencies; one existing moderate minimatch GHSA-g3hv-75wg-m249; zero high/critical; audit exits 1 |
| Browser visual / viewport /200% zoom | Pending: connector failed at Windows sandbox initialization (helper_sandbox_lock_failed / SetNamedSecurityInfoW error5) |
| Backend/hosted | No backend runtime change; backend suite not rerun; no hosted CI execution or remote setup |

The first full run passed 147/148; the new singular-outlet assertion expected no
space before its colon, while the accessible name contained normal whitespace.
It now matches the intended accessible text. Initial lint also rejected a preview
loader variable named module; it was renamed without adding a suppression. The
final full run passed 148/148. Preview generation then completed successfully.

Six new tests cover original branding/standalone accessible mark, real navigation,
API story order and count, long Unicode/plain-text escaping/fallback, and actual
CSS colour-token contrast. Existing route, transport, no-image, scope/cursor,
relative-time and source-link tests remain included. No integration fixture was
run against development PostgreSQL/Redis.

From the root, the production regression check is:

```powershell
python infra/scripts/smoke-frontend-pages.py --stage 7.4a
```

[Current HTTP evidence](evidence/phase7/stage7.4a/http-smoke.json) records the source
hashes, request identities, statuses and inherited failures. The new --stage option
keeps original Stage 7.3-7.4 evidence unchanged. Each run owns and stops its fixture
API and temporary Next process. Four dynamic404 views still appear only in the RSC
payload without JavaScript; they remain failing cases rather than excluded tests.
Successful news/coverage pages retain visible server HTML and no-store behavior.

The development frontend was recreated to avoid the previously observed stale
Windows bind-mount/compiler state for newly added modules. Existing dependencies
and Next configuration already match the image, so no image rebuild was needed.
API, worker, beat, databases and data volumes were left running. The live database
remains empty; fixture headlines appear only in the offline preview/test stack.

## Remaining work

P7-16's visual implementation and automated component/contrast evidence are local;
manual populated viewport/zoom/assistive review is pending due to the browser
sandbox failure. Keyboard semantics/focus styles are present, but automated markup
and colour checks are not a full WCAG conformance assessment. Lighthouse, axe and
seeded Compose E2E remain the later acceptance stage. The four dynamic404 failures,
earlier Phase 4/5 performance failures, moderate advisory, hosted CI and owner
sign-off remain open. No clean aggregate CI or final Phase 7 acceptance is claimed.

Next is 7.4b, reusing Brand/BrandMark and these UI components for the publisher
handoff. No handoff route, ad provider, tracking, live seed/ingestion, migration,
AWS operation, Git commit or push was performed in 7.4a.
