# Stages 7.7–7.8: Tagged freshness and new-headlines checks

Date: 2026-11-15. Base: 30e1d8d plus this implementation.
[ADR 0017](adr/0017-guarded-news-cache-and-global-update-banner.md) records the
security, cache and polling decisions. P7-07/P7-08 have local unit and production
HTTP evidence; P7-09 has clock-controlled component evidence. Activation, browser
and formal phase acceptance remain pending. Previous executed stage descriptions
and evidence are preserved.

## Delivered behavior

First-page articles, ranked stories and story coverage use tagged, validated
success envelopes through the existing API client. Tags match the sender:
articles plus the requested category/tag/publisher or story. Keys bind origin,
operation, policy, canonical query/limit and resource identity. Original
Age/Date/Expires deadlines are checked outside the framework cache on every use;
the 60-second article / five-second story bounds never restart on hits.
Expired/backwards-clock envelopes require an awaited origin read and cannot mask
an outage with old news. Discovery/details, handoff, search/autocomplete,
continuations, updates, errors and uncertain responses remain uncached. Metadata/
page request reuse, dynamic rendering and no-store HTML are retained.

The Node-only /internal/revalidate receiver checks exact Python HMAC-SHA256 bytes,
the real headers, constant-time equality and a 60-second past/future window.
Streaming bodies are bounded at 32 KiB/five seconds. UTF-8/JSON, content type,
encoding, declared length and 1–100 unique allowed tags are validated before any
invalidation. Placeholder secrets fail closed. Invalid requests expose/log no
payload, signature or secret. Unsupported verbs return 405. Duplicates safely
repeat immediate expiration with revalidateTag(tag, {expire: 0}); no replay
database or public purge action exists. Compose passes the existing secret to
the server receiver without enabling backend delivery.

Home/category/tag feeds use their displayed article updates_version for global
checks. An explicitly missing baseline uses since=initial; subsequent poll versions
and load-more never advance the displayed baseline. Visible tabs poll every
45 seconds plus at most two seconds jitter, with one request in flight and the
existing five-second transport timeout. Hidden tabs/navigation/unmount cancel
owned work; generation guards reject late results. Resume has no catch-up loop.
Failures back off and honor Retry-After and the shared public-read cooldown.
Backend quotas remain unchanged.

Counts say “N new headlines across all categories” in a polite atomic live region.
They never move focus or insert/reorder rows. Invalid/expired versions halt checks
and offer explicit recovery. Recovery obtains since=initial, then requires feed
navigation so old rows cannot silently adopt new history. Failed recovery requires
explicit retry after cooldown, including after hidden-tab suspension.
Refresh headlines is a native document link to the cursor-free feed base; both
sections, accumulated pages and baseline are replaced together. Modified clicks
retain the current tab's checks. It works without scripts and respects the same
guarded cache deadlines; it is not a public cache purge.

No Flask runtime/model/service/schema, migration, OpenAPI/type, dependency, font,
image or handoff change is introduced. No test fixture enters development
PostgreSQL/Redis and tests make no publisher network requests.

## Verification

| Check | Actual result |
|---|---|
| Initial new receiver/cache/banner suite | 79 passed in three files; 11.89s |
| Final complete frontend suite | 347 passed in 24 files, no failures/skips; 132.52s, one worker |
| New tests | 80 cases covering authentication/batch rejection, cache identity/deadlines and polling lifecycle/recovery/focus |
| Strict types / lint / formatting / generated contract check | Passed; production build also typechecks the receiver route |
| Production build | Next 16.4.3 passed; seven public page families and receiver are dynamic |
| Python protocol fixtures | Three committed packets reproduce with actual backend sign_revalidation |
| Real production cache/receiver | 10/10 passed; [evidence](evidence/phase7/stage7.7-7.8/cache-receiver.json) |
| Production page HTTP regression | 53 completed: 48 pass and five inherited dynamic404 visibility failures; exits 1; [evidence](evidence/phase7/stage7.7-7.8/http-smoke.json) |
| Content/navigation | 45 visible coverage reports; independent cursors, native links, read reuse, safe handoff and no-image checks retained |
| Python runner lint/format / Compose config | Passed |
| Dependency audit | High-severity gate passes; one moderate finding remains. Initial certificate failure resolved with Node system CA, retaining TLS verification |
| Development restoration | Frontend recreated; home 200 with refresh link/news shell, no Next error marker; receiver GET 405 |
| Sender configuration | Worker checked directly: REVALIDATION_ENABLED=False |
| Browser/axe/Lighthouse/assistive review | Not run in this batch; earlier Windows browser-sandbox limitation remains recorded |
| Backend mandatory integration / aggregate CI | Not rerun: backend/dependencies unchanged; full Phase 3–6 gates remain required in 7.10 |
| Protected ingress / commit timing / activation | Not enabled or claimed; Stage 7.9 remains next |

Initial TypeScript checks caught control-flow narrowing and a test header-union
type; these were corrected before passing checks. An audit retry with an unsupported
pnpm flag was rejected before network access; the successful retry used only Node's
system-CA option. No security check was weakened. The default execution sandbox
initially failed to create its helper (SetNamedSecurityInfoW error 5); authorized
repository commands used the available execution path.

The production proof checks real Next cache reuse, uncached discovery, invalid
signature zero effects, Python-signed selective blocking expiration, unrelated
scope retention, duplicate/global delivery, uncached continuations, body tampering,
expired-data rejection during origin outage and secret absence in browser scripts.
It runs no ingestion/commit dispatcher, browser or ingress; it cannot clear
P7-10/P7-11 or establish a 15-second commit-to-page result. The 60-second banner
target has fake-clock/transport-bound evidence, pending live normal-path proof.

## Reproduce and operate

From frontend, with frozen-lockfile dependencies installed, run sequentially:

```powershell
corepack pnpm lint
corepack pnpm typecheck
corepack pnpm format:check
corepack pnpm contracts:check
corepack pnpm test
corepack pnpm build
corepack pnpm audit --audit-level high
```

On this Windows host, Node's --use-system-ca resolves the audit certificate chain.
Set NODE_OPTIONS for that invocation only; do not disable TLS verification.
After the production build, from the root:

```powershell
./backend/.venv/Scripts/python.exe infra/scripts/verify-frontend-refresh.py
python infra/scripts/smoke-frontend-pages.py --stage 7.7-7.8
./backend/.venv/Scripts/python.exe -m ruff check infra/scripts/verify-frontend-refresh.py infra/scripts/smoke-frontend-pages.py
docker compose config --quiet
```

Both runners own loopback fixture APIs/production Next processes and clean up in
finally. They never use live databases or publishers. Source hashes are recorded;
logs/temporary HTML stay under ignored backend/test-results. The first checks the
public protocol-fixture secret/packets against the real Python signer. The second
retains the five known failing 404 cases. Do not run simultaneous production servers
against one build directory. Serialize tests/builds/acceptance on this machine.

Only the development frontend was temporarily stopped for memory, then recreated
with its updated environment. No image build was needed: mounted source and a
server environment mapping changed, with dependencies/config/assets unchanged.

Next, implement 7.9's disposable protected ingress. Prove public denial of /internal
and /internal/* with no exposed-port bypass, then enable matching fixture secrets
only in that isolated stack and test normal commit/debounce/recovery timing.
Do not enable the existing stack based solely on receiver/cache proof. Host
frontend development needs the same secret in frontend/.env.local, without a
NEXT_PUBLIC prefix; root .env is not read automatically by host Next.js.

Browser/assistive review, inherited 404 failures, the moderate audit finding, prior
API performance failures, mandatory backend acceptance and Lighthouse remain open.
No Git remote is configured; hosted CI and owner sign-off remain pending. This
stage does not commit, push, deploy, migrate, change live data or close earlier gates.
