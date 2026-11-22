# Phase 8a Stages 8a.9–8a.10 verification

[Milestone 8a](../milestone8a_plan.md) and [ADR 0024](adr/0024-admin-interface-and-browser-authority.md)
describe the frontend and Flask authority boundaries.

## Delivered

| Route | What it does |
| --- | --- |
| `/admin/login` | Password and authenticator sign-in, with an allowlisted return destination |
| `/admin/invite` | Accept an invitation by pasting the code or opening the emailed fragment |
| `/admin/enrolment`, `/admin/recovery` | Complete initial setup, owner-assisted reset, or recovery with a saved code |
| `/admin/account`, `/admin/sessions` | Verify identity, change password, replace recovery codes, and review or revoke sessions |
| `/admin/users`, `/admin/invites` | Page through users and invitations, issue and revoke invitations, change roles or active state, reset authenticators, and revoke account sessions |

Admin documents apply a per-response nonce, framing denial, no-store, noindex,
and no-referrer. The application keeps credentials, CSRF, and displayed
one-time codes in memory during their interactions. It waits for the API to
confirm identity before rendering protected data. Owner actions describe the
target and effect, re-read the session and selected target, and ask for a
fresh authenticator code when step-up has expired. Flask continues to enforce
permissions, session state, CSRF, and the last-owner rule inside the request
and transaction boundaries.

## Reproduce locally

From the repository root with the frontend dependencies and pinned Playwright
Chromium already installed:

```powershell
pnpm --dir frontend lint
pnpm --dir frontend typecheck
pnpm --dir frontend contracts:check
pnpm --dir frontend test
pnpm --dir frontend build
pnpm --dir frontend exec playwright test --config playwright.admin.config.ts
./infra/scripts/test-backend.ps1 -PytestArgs @('-q','tests/integration/test_admin_accounts.py','tests/integration/test_admin_guards.py','tests/integration/test_admin_sessions.py')
```

The browser config starts a production Next server bound to loopback. The
browser fixture supplies synthetic API responses and exercises real browser
requests. The last command separately creates disposable PostgreSQL/Redis
services for the Flask policies and write guards. Store browser results under
`backend/test-results/phase8a-admin-browser/`.

## Local results

- Flask account, guard, and session modules passed 148 tests against a unique
  disposable Postgres and Redis project, which was removed after the run. Alembic
  emitted six inherited `get_engine` deprecation warnings. The run selected the
  existing `naijanews-backend:8a8-test` image for the unchanged Flask code.
- Lint, TypeScript, public and admin response-contract checks, and diff whitespace
  checks passed. The eight moved public route files match their previous contents.
- All 360 frontend unit and component tests passed across 28 files. The
  production Next.js 16.4.3 build passed.
- All 13 production Chromium scenarios passed with synthetic users. They cover
  script nonces and privacy headers on admin documents, the public 404 shell,
  the exact Origin and CSRF rotation, entry and recovery, stale selections,
  permission loss, session and account changes, and explicit recovery after an
  uncertain response. Four axe scans passed, including an open confirmation
  dialog, a failure state, and the recovery-code view at 320px.
- The initial browser run recorded five passes and eight failures. The final
  run verifies nonce propagation in the actual HTML, scopes alerts to the admin
  content, and uses an explicit label and control association for the invite role.

## Remaining acceptance

Stage 8a.11 verifies the actual cookie and request path through isolated HTTPS
ingress. Stage 8a.12 includes human assistive review and independent security
review. The in-app Browser tool timed out before interactive inspection. All
database work used the disposable test project. The checkout migration head
is `c880001`.
