# Phase 7 — Stages 7.10–7.11 verification

Recorded 2026-11-16 on the existing feature branch. Implementation of the acceptance
tooling and consumer/operator handoff is local. Formal phase acceptance remains
pending. [ADR 0019](adr/0019-public-frontend-acceptance-and-handoff.md) records the
isolation, dataset and measurement decisions; the [handoff](phase-7-handoff.md)
contains reproducible Windows/Bash commands and rollout/recovery instructions.

## Scope and evidence identity

The production-mode frontend is tested behind the standalone Stage 7.9 nginx
ingress with disposable PostgreSQL/Redis, generated credentials, no development
volumes and no application/data published ports. Only the generated project's
resources are cleaned up. Development PostgreSQL/Redis are preserved; this work
does not apply c510001/c650001 to development or enable its refresh delivery.

The browser runner retains the real normal-commit/Celery/HMAC/HTTP/banner proof,
then adds 45 normally ingested publishers in one coverage cluster, three coverage
pages, additional latest headlines and a long Unicode headline. Exact IDs/counts
are recorded in each dataset artifact. Tests block external requests and fulfill
the fixture publisher locally. Backend fixtures and mandatory Phase 3–6 acceptance
remain separate; browser coverage never replaces those requirements.

Playwright/@playwright/test 1.64.1, axe 4.14.0, Lighthouse 13.6.0 and
chrome-launcher 1.2.3 are pinned in the frontend development dependencies.
Expensive builds, browser runs and backend suites execute sequentially.
The public/outage projects use one worker, zero retries and no focused tests.
`phase7_requirements.py` checks exact required case titles, unique execution,
actual/expected status, retries and reporter errors. A matching test count alone
cannot satisfy the gate. Its regression tests also run locally and in CI.

New evidence lives in [stage7.10](evidence/phase7/stage7.10/). Earlier stage reports
and failed experiments remain historical records. Per-run browser evidence records
the base commit, frontend source identity, source SHA-256 values, individual
outcomes, raw artifacts and verified cleanup. This checkout has uncommitted changes;
the base commit alone does not identify the tested source.

## Quality results and initial trial

[Quality evidence](evidence/phase7/stage7.10/quality-verification.json) retains
commands, runtime details, hashes and compressed raw logs. The test runtime is
Python 3.12 in the pinned backend development image; the host is Python 3.14 /
Node 24.19.0. Final frontend checks use repository-pinned pnpm 9.12.2 via Corepack.

| Check | Actual local outcome |
|---|---|
| Frontend lint / typecheck / Prettier | Pass after the accessibility fix |
| Frontend unit tests | 347 pass / 24 files; final rerun 122.63s |
| Production build | Host build passes; acceptance image also builds its exact labelled source |
| Full backend `--require-integration` | 1,121 pass, zero skips/failures, 887.26s; 62 existing Alembic/Flask-SQLAlchemy deprecation warnings |
| Backend Ruff / strict mypy / imports | Pass; 213 formatted files, 103 typed app files, six kept contracts |
| Bandit / backend dependency audit | Pass; no known dependency vulnerabilities |
| Frontend audit high gate | Pass; one inherited moderate minimatch advisory remains (GHSA-g3hv-75wg-m249), zero high/critical |
| Exact-case evidence gate regressions | Five pass |
| OpenAPI / both generated frontend artifacts | Match committed content; repeat generation is byte-identical after Windows newline normalization |

The default full backend invocation enforces the mandatory registry and rejects
skips/xfails but does not request optional per-case JSON/JUnit files. Its complete
console transcript is retained; do not claim new Phase 4–6 JSON ledgers were
generated. To also write those ledgers, pass `--phase3-evidence-dir` explicitly as
shown in the handoff. Later fixture/branding changes do not change backend
application logic or the inherited test modules.

Initial Windows shell redirection aborted a backend attempt before tests started;
capturing output from a child PowerShell process resolved it. Initial audit TLS
errors were resolved with an export of trusted Windows certificate stores;
verification stayed enabled and certificates are not committed. The host lacks
Flask-Smorest, so OpenAPI export used the pinned image with networking disabled.
[Contract evidence](evidence/phase7/stage7.10/contract-verification.json) records
the newline-only initial comparison and final identical regeneration.

The [first browser trial](evidence/phase7/stage7.10/runs/naijanews-refresh-8c73e9855a46.json)
retains 23 passing / 15 failing public cases, one passing outage case and verified
cleanup. Seven axe scans exposed one shared real defect: the home brand link's
accessible name overrode its visible branding. An intermediate explicit label
still failed in the second run (26 public cases passed / 12 failed); the final
fix removes the override so visible brand content supplies the name, with a
component regression assertion. Two coverage assertions failed because the
Unicode fixture unexpectedly joined the coverage cluster; its wording now avoids
that alias and the seed asserts final stored membership is exactly 45. The
autocomplete assertion selected a hidden native category option; it now scopes
options to the suggestion listbox. The five dynamic 404 failures remain required.
All twelve initial mobile Performance scores failed (70–89); Accessibility was
96 and CLS 0. These samples remain recorded, not discarded by the corrected run.

The final frontend transcript includes a Prettier warning after removing that
override. Prettier subsequently collapsed the Link opening element; the final
format check passes. [The parsed-structure comparison](evidence/phase7/stage7.10/format-only-verification.json)
preserves the measured source and proves the final formatting has identical TSX
node kinds, identifiers, literals, JSX text and children. The production source
identity records the pre-format image; this whitespace-only edit is explicitly
accounted for rather than presented as another full browser run.

## Required acceptance ledger

The machine-readable [P7-01–P7-21 ledger](evidence/phase7/stage7.10/acceptance-ledger.json)
joins quality, browser, measurement and pending-human outcomes. Formal phase
acceptance is false; passing subsets do not override failed required cases.

| IDs | Required outcome and disposition |
|---|---|
| P7-01 | Generated transport/runtime contracts, problem/timeout/304 handling and server-only boundaries: frontend unit/contract checks |
| P7-02–P7-04 | Category letters, attribution, filtered feeds, coverage counts, resource absence/outages: unit, HTTP and production browser cases |
| P7-05 | Native GET/Unicode/phrase/exclusion search, keyboard autocomplete, escaping and backoff: unit and browser cases |
| P7-06 | Scoped cursor pagination, focus, retained rows, retry/expiry and page bounds: unit and browser cases |
| P7-07–P7-08 | Guarded tagged envelopes and Python-compatible exact-byte authentication: unit/protocol tests and normal-path cross-process proof |
| P7-09–P7-11 | Global visible-only polling, internal denial, no port bypass, commit <=15s/server and <=60s/banner, rollback/bursts/recovery: real isolated proof |
| P7-12 | Seven route-family axe/no-JS checks, true visible 404s, keyboard and responsive/zoom checks: required automated cases; manual screen-reader and real browser-zoom review pending |
| P7-13 | Twelve mobile Lighthouse samples (four representative pages × three), every Performance >=90, Accessibility >=95 and CLS <0.1; actual socket-IP saturation and forwarded-header denial |
| P7-14 | Full local quality/inherited acceptance and owned cleanup; handoff delivered; recorded failures retain their disposition |
| P7-15 | Remote/PR/required checks/first hosted green run/owner acceptance: pending owner actions |
| P7-16–P7-21 | News-wire visual system, ID-only handoff, inactive ads, density/topic/source behavior: unit/browser evidence plus pending manual visual/assistive review |

No skipped, expected-failure, retried or missing required browser case counts as a
pass. Hosted `public_acceptance` depends on the existing backend matrix, mandatory
integration, frontend and secret-scan jobs and uploads raw artifacts even on
failure. Its presence is not hosted execution; no remote or push was performed.

## Final production run

[Final run](evidence/phase7/stage7.10/runs/naijanews-refresh-ff52894e4e50.json):
base commit `3bad992513cf7c4703b0fcb4562432d872c8ff6e`, labelled frontend source
`485ec83f5d24a088795889aab330e7516077c5ee8054c7531cb2df3d89456509`.
All eleven inherited ingress/normal-commit/rollback/burst/retry/recovery cases
pass. The fresh fixture contains 140 articles and a verified 45-member coverage
cluster at c650001, with delivery disabled before public-page seeding.

| Required check | Final actual result |
|---|---|
| Public browser cases | 33 pass / 5 fail; all 38 required titles present exactly once |
| Separate API-outage case | Pass; unavailable content is distinct from 404 |
| Axe scans | All seven route families pass with zero violations in the selected WCAG A/AA rules |
| Skips / retries / flaky cases | Zero; required failures remain ordinary failures |
| Responsive/CSS zoom, keyboard/density, search/autocomplete, pagination/recovery, safe handoff | Automated cases pass; manual assistive and real browser-zoom review remains pending |
| Public internal-path denial | 64 denials and no direct-port bypass pass |
| Commit to server / visible banner | Conservative upper bounds 11.783s / 14.527s; both targets pass; focus and existing rows preserved |
| Cleanup | Verified; all profiles in the owned project removed, development resources preserved |
| Git-history Gitleaks | Pass; 39 commits / 24.29 MB scanned, no leaks |

The five failing cases are `/categories/absent`, `/tags/absent`,
`/publishers/absent`, `/stories/9999999` and `/out/9999999`. Each returns true
HTTP 404 but lacks the visible not-found heading/recovery link without scripts.
The unmatched `/unknown-route` recovery case passes. This is a release blocker;
the runner exits **1**, with `passed: false` and `cleanup_verified: true`.

Final mobile measurements use Windows 10.0.19045, Intel i7-7600U @ 2.80GHz,
four logical CPUs, 15.88 GiB RAM and managed Chromium 156.0.8078.4. The raw reports
record mobile 412×823 emulation, simulated network/CPU throttling and each browser
profile/cache state. This is a shared developer host: development services were
not paused, and the read-only history scan also ran during the final measurement
window. No dedicated-machine or production-load claim is made.

| Page | Performance, all three repetitions | Accessibility | CLS |
|---|---|---|---|
| Home | 73 / 70 / 73 | 96 / 96 / 96 | 0 / 0 / 0 |
| Category | 80 / 79 / 77 | 96 / 96 / 96 | 0 / 0 / 0 |
| Story | 76 / 80 / 68 | 96 / 96 / 96 | 0 / 0 / 0 |
| Search | 69 / 69 / 74 | 96 / 96 / 96 | 0 / 0 / 0 |

All twelve Performance scores fail >=90; Accessibility >=95 and CLS <0.1 pass.
Retain all repetitions and investigate the raw main-thread/timing reports, then
repeat the full measurement on an explicitly recorded quiet host after changes.
No score is discarded, rounded into a pass or used to clear prior API performance
failures. Raw compressed JSON and review screenshots are committed with SHA-256
manifests; larger HTML and traces remain in ignored run output and hosted artifact
upload paths. Screenshots attached inline in Playwright JSON remain in that raw
report. All three run histories are retained.

## Measurement and manual limits

Lighthouse uses its recorded mobile preset, simulated throttling, fresh browser
storage/profile for each repetition and shared server cache with original
deadlines. Raw JSON/HTML retain actual throttling, screen emulation, user agent,
benchmark index, hardware, cache policy and dataset. Every sample must meet the
thresholds; poor samples are not retried or discarded. Shared SSR socket-IP quotas
remain unchanged, with pacing between tests/samples. API performance failures from
Phases 4/5 remain open regardless of frontend scores.

The in-app browser connection and recovery attempt both timed out on this host.
Pinned standalone Playwright supplies the automated browser evidence. CSS zoom
and screenshots do not constitute manual 200% browser zoom, visual approval or
screen-reader conformance. A human must record NVDA/VoiceOver (or equivalent),
browser/device versions, keyboard/topic-bar navigation, focus, density, long text
and narrow layout outcomes. The handoff lists these remaining actions explicitly.

The inherited dynamic-resource no-JavaScript 404 finding stays a required failure
until a supported fix preserves real HTTP 404 and visible recovery content. Do
not suppress it, use a soft 200, invert the expectation or claim an empty page is
acceptable. Earlier experimental HTTP evidence is retained with its own source
hashes and does not identify the final runtime source.
