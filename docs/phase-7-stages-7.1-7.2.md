# Stages 7.1-7.2 - Public API client and UI foundations

Date: 2026-11-14. Base commit: 586c11c plus the previously authorized, uncommitted
Stage 7.0 documents. The owner requested these two implementation stages together.
[ADR 0012](adr/0012-public-frontend-integration.md) controls integration decisions;
[the plan](../milestone7_plan.md) retains later dependencies and acceptance gates.

## Delivered behavior

The browser-safe `src/lib/api/client.ts` exposes `createApiClient().request` with
13 fixed public operations: health, readiness, articles/article, categories,
tags/tag, publishers/publisher, stories/story, search and updates. Query/path and
response types come from generated OpenAPI `paths` and `components`. Calls cannot
select an arbitrary URL, inject headers or forward unknown query parameters.
Slugs and positive safe IDs are validated before transport; unsafe numeric response
IDs fail the contract check rather than silently rounding an identifier.

Runtime response rules in `response-contract.json` are generated from the committed
OpenAPI, including referenced objects and constraints. `pnpm types` refreshes both
artifacts; `pnpm contracts:check` verifies the runtime artifact. Local contract
runners and the existing CI definition now compare both. The validator implements
the current schema subset and the generator rejects unsupported composition/types;
new contract features require extending validation first. No new dependency or API
schema was added. Existing schema.d.ts and pnpm-lock.yaml have no semantic diff.

Every request uses no-store, omitted credentials, rejected redirects, a five-second
timeout and caller cancellation. No automatic retry occurs. `ApiError` distinguishes
problem, HTTP, contract, network, timeout, aborted and input failures. Numeric status,
problem code/field details and parsed Retry-After are retained for downstream UI;
transport exception details are not exposed. Responses retain the data/meta envelope.
The client currently sends no conditional validators; an unsolicited bodyless 304
is a protocol error and is never JSON-parsed or paired with an unrelated body.

Freshness metadata preserves a conservative original deadline from Cache-Control,
Age, Date and Expires, subtracting transport time and a skew margin. Story/search
reads have a five-second ceiling; health, readiness and updates have no cacheable
deadline. Missing/conflicting/stale headers refuse admission. This is metadata for
Stage 7.7; no tagged cache or receiver is activated in this stage. Discovery/search/
continuations remain no-store under ADR 0012.

`src/lib/api/server.ts` imports server-only and supplies API_INTERNAL_URL, keeping
server configuration outside browser-safe code. Existing getHealth consumption
moves to this adapter. Browser calls default to same-origin; NEXT_PUBLIC_API_URL
selects a separate public origin for local development. Root `.env.example` and
Compose document/pass that public value. Next.js on the host reads
`frontend/.env.local`, not the root .env automatically. Example host values:

```dotenv
API_INTERNAL_URL=http://127.0.0.1:5000
NEXT_PUBLIC_API_URL=http://127.0.0.1:5000
```

Leave NEXT_PUBLIC_API_URL empty behind the later same-origin ingress. Never put an
internal origin or signing secret in a NEXT_PUBLIC variable. Compose changes here
were syntax-checked; running services were not recreated.

## Shared UI

The root layout now renders PublicShell with brand, primary navigation, skip link,
one focusable main landmark and attribution footer. Its category navigation accepts
generated Category values for subsequent page integration. Internal Next links have
prefetch disabled. Category data fetching and the public news/search routes remain
Stages 7.3-7.5; the home content is still the health placeholder inside the new shell.

HeadlineList and StoryList render semantic sections/lists, escaped headline/summary
text, publisher attribution, Phase 6 category letters and source links with
`target="_blank" rel="noopener noreferrer"`. New-tab behavior is announced in the
link label. Defensive URL checks suppress unsafe outbound links. Coverage links use
the API publisher_count, not the short other_outlets preview. No publisher image,
SVG, bitmap, remote font or media request is introduced.

PublishedTime uses a supplied common `now` snapshot for stable initial rendering.
Relative time is visible; accessible/title text includes the absolute date in
Africa/Lagos with WAT, while the machine-readable datetime remains UTC. Invalid
dates have explicit fallback text. There is no automatic clock update/hydration
state or focus-changing timer. Loading, empty and unavailable states remain distinct;
loading/error route boundaries and an interactive retry button use the same pieces.

CSS provides wrapping navigation, narrow/wide spacing, reserved icon dimensions,
visible focus, minimum navigation targets, high-contrast text and reduced-motion
behavior. Manual responsive/zoom/screen-reader verification remains pending.

## Consumer examples

```tsx
// In a Server Component; do not import this adapter into browser components.
import { serverApi } from "@/lib/api/server";
import { HeadlineList } from "@/components/headline-list";
const { body, freshness } = await serverApi().request("articles", {
  query: { category: "politics", limit: 20 },
});
// Capture one now value per render and pass it to every time-bearing section.
const now = Date.now();
<HeadlineList id="latest" title="Latest headlines" articles={body.data} now={now} />;
// freshness.expiresAt is metadata only; Stage 7.7 will guard cached reuse.
```

```ts
// In a browser enhancement; no internal origin, secret or arbitrary fetch URL.
import { createApiClient } from "@/lib/api/client";
const controller = new AbortController();
const result = await createApiClient().request("search", {
  query: { q: "Oyo", category: "politics", limit: 20 },
  signal: controller.signal,
});
// Use result.body.meta.next_cursor unchanged; recovery belongs to Stage 7.6.
```

## Verification

| Check | Result |
|---|---|
| Pinned tooling | corepack pnpm 9.12.2; Node v24.19.0; frozen offline install unchanged |
| Frontend tests | 99 passed in eight files, zero failed/skipped; single worker; 49.01s |
| ESLint / TypeScript / Prettier | Passed |
| Runtime contract freshness | Passed; repeated generation is byte-identical |
| Public contract/types | Existing OpenAPI/schema.d.ts unchanged; only new runtime artifact generated |
| Production build | Next16.4.3 passed; home remains dynamically server rendered |
| HTTP production smoke | Temporary owned server on127.0.0.1:3107: HTTP200, no-store HTML, one main, skip navigation and health status; stopped afterward |
| Browser asset scan | No API_INTERNAL_URL, REVALIDATION_SECRET or tested internal-origin strings in built static JS/maps |
| Compose syntax / whitespace / documentation | docker compose config --quiet, git diff --check and 151 local Markdown links/anchors passed |
| Dependency audit | 605 dependencies; one existing moderate minimatch GHSA-g3hv-75wg-m249; zero high/critical; audit exit1 |
| Browser visual/zoom | Pending: browser connection timed out, retry failed Windows sandbox ACL initialization (SetNamedSecurityInfoW error5) |
| Backend/hosted acceptance | No backend runtime changes; backend suite not rerun; no hosted run or remote configuration |

Tests cover all 13 operations, query allowlists compared with OpenAPI, safely encoded
query punctuation, private/public origin separation, unsafe IDs/URLs, malformed
JSON/envelopes, problem variants400/404/422/429/503, Retry-After, bodyless304,
cancellation/timeout/cleanup, original response age and stale/uncertain headers.
Component tests cover landmarks/labels/current-page state, safe links and escaping,
category fallback, publisher counts, retry and stable WAT/relative time boundaries.
Existing Phase 6 Unicode/contrast/icon tests remain included.

The first run had95 passes and two test failures because Vitest's browser-oriented
import.meta.url was passed to filesystem reads. Tests now resolve repository fixture
paths from the frontend working directory. An initial lint run rejected native
home anchors; these were changed to Next Link with prefetch=false. The runtime
contract check also exposed Windows newline differences; generated LF output and
normalized comparison now make regeneration stable. These checks then passed.
Initial commands used host pnpm12.18.0; final frozen install/checks/build use the
project's pinned pnpm9.12.2. Downloading that version initially hit TLS trust errors;
using the existing Windows-root CA bundle for that process succeeded without
disabling HTTPS verification. The audit used the same trust configuration.

Reproduce from frontend with the declared package manager:

```powershell
corepack pnpm install --frozen-lockfile
corepack pnpm types
corepack pnpm contracts:check
corepack pnpm lint
corepack pnpm typecheck
corepack pnpm format:check
corepack pnpm exec vitest run --maxWorkers=1
corepack pnpm build
corepack pnpm audit --audit-level high
```

P7-01 and P7-02 foundation tests are delivered; full browser/accessibility and page
acceptance remain later gates. The Windows browser failure means no visual pass,
Lighthouse result or full WCAG claim is made. Existing Phase4/5 performance failures,
Phase6 visual review, the moderate advisory, hosted CI and owner sign-off remain
open. Development database rollout from c410001 through c510001/c650001 remains
pending. No live migration, ingestion, refresh enablement, AWS operation, commit or
push was performed. The earlier Stage7.0 baseline JSON remains a historical source
snapshot and is not rewritten to disguise subsequent source changes.
