# Phase 8a acceptance ledger

The [milestone plan](../milestone8a_plan.md), [operator handoff](phase-8a-handoff.md)
and [ASVS review](security/phase-8a-asvs.md) record the engineering and human
gates for the admin account foundation. Local implementation and verification
are tracked separately from deployment, independent review, hosted CI and owner
acceptance.

## Reproduce the required local gates

Use the repository's backend development image and frozen frontend
dependencies. Install the Playwright Chromium revision pinned by the frontend.
Run the heavy lanes in order. Outputs under `backend/test-results/` are local
artifacts, with selected sanitized evidence under [docs/evidence](evidence/phase8a/).

```powershell
./infra/scripts/test-backend.ps1 -PytestArgs @('--require-integration','--phase3-evidence-dir=test-results/phase8a-backend','--junitxml=test-results/phase8a-backend/full.xml')
./infra/scripts/accept-admin-frontend.ps1 -ContainerBrowserImage 'mcr.microsoft.com/playwright:v1.64.1-noble'
```

```bash
bash ./infra/scripts/test-backend.sh --require-integration --phase3-evidence-dir=test-results/phase8a-backend --junitxml=test-results/phase8a-backend/full.xml
bash ./infra/scripts/accept-admin-frontend.sh
```

Build the frontend dependency image tagged `naijanews-frontend:latest`
before the HTTPS runner. On hosts with Windows loopback TLS resets, pull the
pinned image shown in the PowerShell example. It runs the live browser inside
the ingress namespace from [Stage 8a.11](phase-8a-stage-8a.11.md). The Bash
wrapper accepts the same image via `--container-browser-image`. Each browser run
uses a fresh result directory and validates both reports from that invocation.

The [CI workflow](../.github/workflows/ci.yml) records the commands for
backend Ruff, mypy, import contracts, dependency and Bandit checks, redacted
Gitleaks, frontend lint/types/format/unit/build/audit, and public and admin
OpenAPI/type drift. The [credential benchmark](../infra/scripts/benchmark-admin-credentials.py)
runs in the Linux backend image with network disabled. Its reviewed bounds
are p95 ≤ 1,000 ms and peak RSS increase ≤ 128 MiB at one and two slots.

The pytest gate keeps Phase 3 through Phase 6 and requires the exact Phase 8a
parameter IDs for 105 required cases and successful setup, call and teardown
reports. The new matrix checks 22 operations across 15 authority states,
including the optional runtime spec. Each of the 15 write operations has
separate missing and incorrect CSRF checks. The gate rejects
skips, xfails and using `--runxfail`. The browser runner requires every
synthetic case, every real journey, both lane reports, a successful exit and
owned HTTPS cleanup. Synthetic and real browser results have separate
inventories. The existing Phase 7 gate remains in the workflow with its own
artifact and outcome.

## Current local results

- All 780 disposable integration cases passed setup, call and teardown.
  All eight Phase 8a requirement groups passed, as did the retained Phase
  4–6 requirement groups and the Phase 3 gate. The test project removed its
  containers and network.
- Ruff lint and formatting, strict mypy across 125 application files, all
  six import contracts, and Bandit passed. The declared backend runtime
  and development requirements audit found zero known vulnerabilities.
  Both Flask OpenAPI exports matched the committed files byte for byte.
  Frontend ESLint, TypeScript, Prettier, and regeneration of both OpenAPI
  client contracts passed. Vitest passed all 360 tests across 28 files.
- The installed local test image audit exited nonzero. It reported 12 entries
  for six unique advisory IDs against pip 25.0.1. This toolchain finding
  remains open separately from the declared requirements audit.
- Gitleaks found zero leaks across 47 commits and in a snapshot of the changed
  working source. It initially flagged the benchmark artifact's SHA-256 when
  its filename appeared as the JSON key. The final manifest records filenames
  and digests in separate fields.
- The frontend audit passed the CI high-severity threshold with pinned
  pnpm 9.12.2. It found eight moderate advisories, seven in the pinned
  Next.js version and one in the lint tool's minimatch dependency. The
  Windows default Node trust chain initially failed. The audit succeeded
  using the host's public CA bundle and full verification. The report records
  these findings for security disposition.
- The production Next.js build and all 15 synthetic Chromium cases passed
  without skips or retries. The keyboard-only dialog and axe checks passed
  at 640px and 1280px with 200% CSS zoom. Manual assistive testing remains
  pending.
- The fresh HTTPS run passed all five required groups, including six real
  Chromium journeys, one simulated provider failure followed by delivery
  recovery, both dependency outages, and cross-process proof consumption
  and revocation. Chromium and the TLS probe ran from the pinned Linux
  browser image in the ingress namespace on Windows. Cleanup left zero
  containers and networks. [HTTPS evidence](evidence/phase8a/stages8a.12-8a.13/https-evidence.json)
- The isolated Argon2 probe passed on the four-CPU Linux x86-64 WSL2
  VM. Known and unknown account p95 values were 58.66 ms and 68.55 ms at
  one slot, and 144.38 ms and 124.47 ms at two slots. Peak RSS increased
  by 38.13 MiB against the 128 MiB limit. [Raw samples](evidence/phase8a/stages8a.12-8a.13/credentials.json)
- All 16 gate fixture cases passed on Linux Python 3.12 and Windows Python
  3.14. They cover the exact Phase 8a parameter requirement, missing
  dependencies, and skipped, xfailed, and missing integration outcomes.

The initial focused Flask matrix returned 23 passes and 27 failures. The
fixture expected a client request ID instead of the server-generated
correlation ID, omitted the optional runtime docs route from its comparison,
and exposed three new actions missing from the audit allowlist. The corrected
matrix and additional viewer/editor step-up cases passed all 54 Flask cases.
The first full attempt was interrupted after 171 passes to move off the
Windows source mount. Its pytest ledger and owned cleanup were preserved.
The byte-verified 293-file Linux snapshot ran the full suite and recorded
1,397 passes and 10 failures. All ten failures were in the superseded unit
fixtures for the gate registry. The corrected fixture file passed all 16
cases on both platforms. The raw combined exit remains a failure, and the
integration and corrected fixture results are retained with their source
hashes. [Machine-readable evidence](evidence/phase8a/stages8a.12-8a.13/verification.json)

The first combined browser run passed all 15 synthetic and six real Chromium
cases. The HTTPS lane then failed when the delivery fixture's Docker state
command timed out at 120 seconds. The remaining live groups did not run.
Cleanup removed the owned containers and networks. The successful retry
closed stdin for commands that take no input and started a fresh stack.
[Earlier browser evidence](evidence/phase8a/stages8a.12-8a.13/browser-earlier-trials.json)

## Evidence by acceptance item

| ID | Evidence and remaining disposition |
| --- | --- |
| P8A-01 | [Contracts and threat model](phase-8a-stage-8a.0.md), [ASVS review](security/phase-8a-asvs.md). Independent security disposition pending. |
| P8A-02 | [Storage and ACL evidence](phase-8a-stages-8a.1-8a.3.md) and required populated round trips through `c880001`. Populated environment rollout remains an operator gate. |
| P8A-03 | [Credential primitive evidence](phase-8a-stages-8a.1-8a.3.md) and the recorded local capacity probe. Breach corpus and organization-specific vocabulary decisions remain open in the ASVS review. |
| P8A-04 | Exact adjacent TOTP counter variants and independent-process exchange races. [HTTPS evidence](phase-8a-stage-8a.11.md) |
| P8A-05 | Recovery generation, consumption and replacement with restricted setup. [Lifecycle evidence](phase-8a-stages-8a.6-8a.7.md) |
| P8A-06 | Secure cookies and timeout proof, cache/SQL failure, logout, rotation primitives and durable revocation. [Session evidence](phase-8a-stages-8a.4-8a.5.md) [HTTPS evidence](phase-8a-stage-8a.11.md) |
| P8A-07 | Factory guard plus an independent Flask route inventory and matrix covering anonymous, restricted contexts, all roles with fresh/missing/expired step-up, stale and disabled authority. Includes bodyless HEAD and OPTIONS. |
| P8A-08 | Missing and wrong CSRF tested independently against every real mutation with valid operation input and suitable authority. Public CORS, exact admin origin and internal denial use the isolated HTTPS profile. [HTTPS evidence](phase-8a-stage-8a.11.md) |
| P8A-09 | Required exact account-state variants, shared Redis quotas, and durable lockout under concurrency. [Guard evidence](phase-8a-stages-8a.4-8a.5.md) |
| P8A-10 | Audit on bootstrap and transitions across password-only, setup and completed login. Fixed-length step-up and expiry in real Chromium. [HTTPS evidence](phase-8a-stage-8a.11.md) |
| P8A-11 | Invite creation, original expiry, reissue/revocation and one-use race. [Lifecycle and API evidence](phase-8a-stages-8a.6-8a.7.md) |
| P8A-12 | Credential-generation revocation and competing last-owner changes across two Flask processes. [HTTPS evidence](phase-8a-stage-8a.11.md) |
| P8A-13 | Every real HTTP mutation has an independently checked primary logical audit. Derived security events have distinct actions. Tests check server request correlation, allowlisted metadata, and rollback on audit failure. |
| P8A-14 | Required owner/recipient, private delivery, commit/rollback, retry, country and provider cases. Real SES and AWS verification remain deployment gates. [Delivery evidence](phase-8a-stage-8a.8.md) |
| P8A-15 | Live request results validate against the committed admin schema in the route and mutation matrix. Runtime docs are enabled in a separate test app. Cold/repeated export and public/admin client drift checks are recorded below. |
| P8A-16 | Real HTTPS, per-request nonces, framing denial, API and document no-store/noindex, and isolated/public ingress checks. Native Windows host TLS and actual deployment ingress have separate dispositions. [Stage 8a.11](phase-8a-stage-8a.11.md) |
| P8A-17 | Production Chromium, permission loss, keyboard dialog, zoom, responsive and axe checks. Manual screen reader, platform password-manager and assistive review pending. |
| P8A-18 | Local and inherited results below. Independent security review and production capacity are open. |
| P8A-19 | [Operator handoff](phase-8a-handoff.md) delivered. Named owners, deployment profile, hosted CI and owner acceptance pending. |

## Preserved inherited dispositions

- Phase 3 through Phase 6 correctness remains in the same mandatory backend
  command. Prior published evidence keeps its revision and disposition.
  Public/search benchmark targets and earlier audit findings retain their
  original results. [Phase 4 verification](phase-4-verification.md)
  [Phase 5 verification](phase-5-verification.md)
  [Phase 6 verification](phase-6-verification.md)
- Phase 7 retained five visible dynamic 404 failures without scripts and all
  12 mobile Performance samples below the threshold. Earlier Accessibility
  and CLS results keep their recorded dispositions. Browser environment and
  manual/hosted acceptance remain separate. [Phase 7 verification](phase-7-verification.md)

## Release status

| Gate | Disposition |
| --- | --- |
| Implementation | Stage 8a.12 guards, route and audit evidence, and Stage 8a.13 handoff are present. |
| Local verification | 780 mandatory integration, 16 corrected gate fixtures, 360 frontend tests, both browser lanes, and the resource probe passed. The combined backend trial and installed-image audit retain their nonzero outcomes. |
| Independent security review | Pending named reviewer and disposition of the open ASVS controls. |
| Manual accessibility | Pending a human screen-reader/assistive review and production password-manager check. |
| Environment-enabled | Pending approved populated rollout, operated least-privilege role, ingress, keys, country data and SES. |
| Hosted verification | Pending configured GitHub remote, authorized feature-branch PR and a green hosted run. |
| Owner acceptance | Pending named owner decisions and sign-off. Phase 8b requires the owner decision. |
