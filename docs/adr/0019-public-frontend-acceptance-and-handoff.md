# ADR 0019: Production frontend acceptance and operator handoff

Date: 2026-11-16. Status: implemented locally; acceptance outcomes are recorded
separately in [verification](../phase-7-verification.md).

## Decision

Stage 7.10 extends the standalone Stage 7.9 lab instead of creating a second
Compose topology. `accept-public-frontend.py` inherits the real commit, signed
HTTP, nginx denial and visible-banner proofs, then stops fixture delivery and
adds deterministic public content through the normal seven-stage ingestion path.
It owns generated credentials, unique project names and disposable PostgreSQL /
Redis tmpfs. Development databases and volumes are never acceptance targets.

Use pinned development dependencies: Playwright/@playwright/test 1.64.1,
@axe-core/playwright 4.14.0, Lighthouse 13.6.0 and chrome-launcher 1.2.3. The
Playwright package pins the managed Chromium revision. Production dependencies
and Flask API contracts remain unchanged. New packages supply browser assertions,
WCAG checks and repeatable mobile measurements; they do not enter user flows.

One browser worker, zero retries, no focused or skipped required tests. Browser
projects run sequentially, including a separate API-outage project. Browser
requests are confined to the owned ingress; the publisher handoff is fulfilled
locally. No test fetches a real publisher or arbitrary destination. The production
Next image excludes browser/test files from its runtime-only TypeScript pass;
the host and CI still typecheck all test sources with development dependencies.

The public dataset deliberately uses 45 publishers for a 45-member coverage
cluster, plus the refresh corpus, additional latest articles and a Unicode/long
headline. This replaces the proposed 240-row/4-publisher browser corpus in the
7.0 baseline: 45 independently attributable coverage sources and three pages
make coverage ordering/count failures easier to detect with less host memory.
Same-member filtering, hidden/inactive eligibility, classification holdouts and
assignment races remain mandatory in the full backend integration registry.
Browser data is not substituted for those backend proofs. Record actual IDs,
counts and state in each run rather than assuming a seed count.

Lighthouse samples home/category/story/search three times each, one owned Chrome
process at a time. Use the mobile preset, simulated throttling, fresh browser
storage and the shared server cache with its original deadlines. Record every
sample, hardware, tool versions, settings, cache policy and raw JSON/HTML. The
implemented gate requires every sample to meet Performance >=90, Accessibility
>=95 and CLS <0.1, stricter than the baseline's median score requirement. Do not
retry or discard a poor score. This is a local fixture measurement, not a claim
about production traffic or earlier API benchmark failures.

## Evidence and failure handling

Stage 7.10 writes new evidence under `docs/evidence/phase7/stage7.10`; it never
rewrites executed stages. Keep per-run outcomes, source identities and SHA-256
artifact manifests. Commit compressed raw JSON and review screenshots; retain
larger HTML/traces in ignored test output and hosted artifacts. Cleanup runs even
when a required assertion fails. A failed required case exits nonzero; a pending
manual review or hosted run cannot be counted as a pass.

The inherited dynamic no-JavaScript 404 defect remains a required failing case
until a supported fix preserves both real HTTP 404 and visible server HTML.
Adding the experimental global-not-found convention was tested and did not fix
matched dynamic notFound responses; that ineffective runtime change was removed.
The upstream [Next.js report](https://github.com/vercel/next.js/issues/99793)
describes the same symptom. The repository's own HTTP/browser evidence controls
the finding. Do not hide it with a soft 200, skip or test expectation inversion.

Stage 7.11 provides routes, contracts, rollout/backup/recovery, network/secret
requirements and human actions. Implementation, local verification, environment
enablement, hosted verification and owner acceptance are distinct states. No
remote creation, push, live migration, production deployment, advertising or
refresh activation follows merely from delivering this handoff.
