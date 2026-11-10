# Phase 4 Stage 4.1: Public contract foundations

Date: 2026-11-09

## Scope and implementation

Implemented at the owner's explicit request while Stage 4.0 remains outstanding.
[ADR 0003](adr/0003-public-contract-foundations.md) records the choices needed for
these foundations; [the milestone plan](../milestone4_plan.md) retains the remaining
prerequisites. This is not Phase 3/4 acceptance.

- `app/core/pagination.py`: bounded, versioned HMAC cursor codec with endpoint,
  filter, and sort binding, typed positions, UTC validation, and expiry.
- `app/schemas/public.py`: strict query parsing, positive IDs, slugs, UTC timestamps,
  cursor fields, page metadata, and an image field that always serializes to null.
- Domain schemas: article, story, category, tag, publisher, and update allowlists
  plus list/detail envelopes. Nested schemas also exclude internal fields.
- `app/errors.py`: `InvalidCursor` maps to HTTP 400 problem+json. Existing domain
  validation and ordinary query validation retain HTTP 422.
- 107 added tests cover the codec, request boundaries, nested output filtering,
  null media, and Flask-Smorest/webargs HTTP behavior through test-only routes.

No production routes, read queries, migrations, dependencies, ingestion changes,
or frontend feature changes are part of this stage. Existing unrelated edits in
`frontend/src/app/layout.tsx` and `page.tsx` were preserved.

## Verification

Checks run from the repository root or `backend/` as appropriate:

| Check | Result |
|---|---|
| New codec/schema/HTTP tests | 107 passed |
| Full disposable PostgreSQL/Redis suite, original working directory | 538 passed, 1 failed, no skips; the existing cross-process refresh test exceeded its 30-second worker readiness deadline |
| Full suite from a byte-for-byte source/fixture copy | 539 passed, including all 173 integration tests, no skips; 269.87 seconds |
| Ruff check and format check | Passed; 139 Python files checked |
| Strict mypy | Passed on 72 application files |
| Import Linter | All six contracts kept |
| Bandit application scan | Passed |
| Public OpenAPI export and frontend type generation | Passed; artifacts unchanged because production routes remain health-only |
| Frontend lint, typecheck, format | Passed |
| Frontend tests | 2 passed |
| Frontend production build | Passed |
| Backend dependency audit | Passed using the system trust store; no known vulnerabilities (local project package is not on PyPI) |
| Frontend dependency audit | Passed at the required high-severity threshold using the system trust store; one existing moderate advisory remains |
| Git whitespace check | Passed |

The full suite uses `./infra/scripts/test-backend.ps1`, which provisions a unique
disposable PostgreSQL 16/Redis 7 project, applies migrations, and enforces the
existing Phase 3 integration gates. It does not target development data. Tests do
not call live publishers.

The original working-directory run and an isolated retry both exceeded the refresh
worker's 30-second readiness deadline. The same test passed against committed HEAD
in a temporary directory and against the current application code in a temporary
source copy. No timeout, assertion, worker behavior, or production code was changed
to obtain that result; the underlying timing cause has not been established.

An initial archive-based full run passed 536 tests, including cross-process refresh,
but failed three clustering tests at the fixture checksum assertion. `git archive`
emitted different corpus bytes from this Windows working copy: the archive SHA-256
starts `7f010c4a`, whereas the recorded and working-copy digest starts `d83d610d`.
This is a checkout/fixture portability issue to resolve in Stage 4.0 before hosted
acceptance. The final verification copy preserves and checks SHA-256 hashes for
every copied source and fixture file, excluding local virtual environments and
caches. The final full run passed all 539 tests with strict integration gates enabled. Its 24 warnings are existing migration API deprecations. Temporary copies and their disposable service projects were cleaned up.

The host virtual environment uses Python 3.14; the full Docker suite uses the
project's Python 3.12 runtime. GitHub Actions and the Git-history Gitleaks scan have
not been run here; the Gitleaks executable is not installed on the host. No green
hosted CI result is claimed.

Initial dependency audits failed because the default Python/Node certificate bundles
could not verify the local issuer. Retrying `pip-audit` with the installed pip-vendored
`truststore` injected into SSL and pnpm with process-scoped `NODE_OPTIONS=--use-system-ca`
succeeded. TLS verification remained enabled; no application settings or dependencies
were changed.

The moderate frontend advisory affects the unchanged `minimatch` dependency:
[GHSA-g3hv-75wg-m249](https://github.com/advisories/GHSA-g3hv-75wg-m249), globparts
amplification. No high/critical findings were reported.

## Remaining prerequisites and service responsibilities

Stage 4.0 still needs the reviewed concurrent content-hash deduplication fix,
hosted acceptance and owner sign-off, and the remaining read consistency decisions.
D18 seed review drafts remain inactive.

The cursor codec validates snapshot identities and expiry but does not implement
snapshot storage, existence checks, or query consistency. Later services must select
expiry lifetimes, enforce bounded storage, reject missing snapshots, and satisfy the
concurrent/backdated insertion acceptance gate. A signed cursor is not authorization.

Marshmallow dump allowlists are not visibility checks. Stage 4.2 must supply eligible,
bounded projections; serialization does not validate list lengths or prevent lazy
database access by itself. Stage 4.6 must implement an accurate durable updates
protocol; the `version` string is opaque and is not an article count.

No snapshot persistence, response caching, ETag handling, rate limiting, or public
news endpoints are claimed by this checkpoint.
