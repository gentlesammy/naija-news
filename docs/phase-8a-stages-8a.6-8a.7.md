# Stages 8a.6–8a.7: Authentication and account lifecycle

Date: 2026-11-22. Branch: `feat/phase-8a-auth-account-lifecycle`.
Scope and decisions: [plan](../milestone8a_plan.md),
[ADR 0022](adr/0022-admin-authentication-and-account-lifecycle.md).

## Delivered behavior

Thin Flask-Smorest routes now expose password/TOTP login, restricted enrolment,
recovery, me/logout/step-up, password changes, recovery-code regeneration, own
sessions, and owner user/invitation/session management. They use the existing
default-deny guard, durable SQL session authority, bounded Redis state and
transactional audit foundation. Public API contracts remain separate.

Migration **c860001** follows **c810001** and stores only encrypted pending TOTP
factors on challenges. Confirming a replacement is atomic; an unconfirmed secret
cannot displace a usable owner's current factor. Routine changes preserve at least
one active enrolled owner. No development migration, account creation, restart,
delivery activation, deployment, remote or push is performed by this work.

## Operator procedure

Use migration credentials to apply the new head in the intended backed-up
environment. Runtime credentials must retain the previously reviewed restricted
role; a superuser is not proof of audit protection. Configure the existing explicit
credential keyring and exact HTTPS `ADMIN_ORIGIN` before enabling these journeys.
Never run bootstrap/recovery against an unintended database.

From `backend/`, using a private terminal in the intended runtime environment:

```text
flask --app wsgi admin create first-owner@example.test --role owner
flask --app wsgi admin reset-2fa affected@example.test
flask --app wsgi admin reset-2fa sole-owner@example.test --emergency
```

`create` asks for a hidden, confirmed password and refuses any installation with
an existing admin row. It creates a pending owner and displays a one-use ten-minute
ticket. Obtain `/api/v1/admin/auth/csrf` on the same HTTPS origin, then submit JSON
`{token, password}` to `/api/v1/admin/auth/enrolment/start` with the bound CSRF header.
Use the returned secret/provisioning URI in an authenticator; submit its six-digit
code to `/auth/enrolment/confirm` with the rotated CSRF token. Save the ten returned
recovery codes privately once. Enrolment clears the restricted context; log in
separately with password and a new unused TOTP. The enrolment code cannot be reused.

For an expired/lost first-owner ticket, use the audited `reset-2fa` procedure on
that pending account, rather than attempting another bootstrap. Routine reset
retains the password, revokes sessions and requires new factor enrolment. A sole
usable owner cannot use routine reset. Emergency reset instead displays a fresh
factor in the private operator terminal and requires a hidden TOTP confirmation
before changing anything. It preserves the active-owner invariant, revokes all
sessions and old recovery codes, and still requires normal password/new-TOTP login.
Regenerate recovery codes after login and a separate fresh step-up.
Operator replacement does not clear a temporary lockout; honor its remaining
deadline. Only a complete successful password/TOTP login clears accumulated failures.

Owners invite a second owner through `POST /users/invites` after fresh step-up.
Deliver the once-returned token privately; no sender is active yet. The recipient
uses a fresh CSRF context and posts a chosen password to
`/invites/{token}/accept`, then confirms the assigned TOTP before logging in.
Resend is another POST for the same email; it invalidates unused old invitations
and pending setup. Revoke unused invitations with DELETE. Account lists and own
sessions expose safe IDs, never bearer hashes, encrypted secrets or stored tokens.

Every admin mutation uses JSON, exact Origin and the bound CSRF header. Password
change requires current password and fresh step-up and revokes all sessions,
including the actor. Recovery codes alone never grant normal admin authority.
Uncertain mutations must not be automatically retried. A consumed proof cannot be
replayed after a dependency failure; start the appropriate entry flow again.

## Verification

Final-source static checks pass Ruff lint/format, strict mypy on 122 application
files, all six import contracts and Bandit. Cold/repeated factories match both
committed specs; the public spec retains 13 paths and the admin spec has 20 paths.
Public OpenAPI/types/runtime artifacts have no Git diff. Separate admin TypeScript
and runtime rules regenerate successfully, and both runtime-contract checks pass.
The corrected final unit batch passes **44 tests**. The mandatory backend run
passes **1,324 tests** with zero failures or skips, including 712 integration tests
and 72 account lifecycle cases. The run took 28m 14s and emitted 74 existing
Flask-Migrate deprecation warnings. It produced the inherited Phase 3 clustering
and refresh evidence and the Phase 4–6 acceptance ledgers. The runner removed its
disposable PostgreSQL, Redis and network resources after completion.

Frontend lint, type checking, formatting, both runtime contract checks, **351
tests across 25 files**, and the production build pass. The generated frontend
types cover all admin operations. Frontend screens and transport for these new
operations are scheduled for Stages 8a.9–8a.10.

The pinned backend runtime and development requirements audit reports no known
vulnerabilities. Gitleaks reports no leaks in 43 Git commits or in the changed
working files. The initial frontend audit failed to verify the registry certificate.
A retry with Corepack and Windows system trust, run from `frontend/` to select
pnpm 9.12.2, reports eight moderate advisories and zero high or critical advisories.
The command still exits 1. The earlier installed-image audit findings remain open.
The [evidence manifest](evidence/phase8a/stages8a.6-8a.7/verification.json) indexes
the test, contract, audit and cleanup artifacts and records the source hashes used
by the mandatory run.

Retained trials explain corrected harness assumptions: the first new-case trial
passed 26/30; failures involved a GET-only contract helper, an invalid expiry
fixture and a caller-held read transaction. The expanded focused trial passed
143/144; its remaining assertion incorrectly treated OpenAPI path parameters as
operations. A subsequent batch passed 135/136, including all 72 lifecycle cases;
the remaining assertion expected different Click punctuation when rejecting a
password command-line argument. The final unit run verifies the corrected check.
The first mandatory attempt was deliberately interrupted after 570 passes and one
stale assertion that GET login still returned 404. It now verifies missing paths,
registered login GET/OPTIONS and continued public-limiter exemption. Partial runs
are not accepted as green mandatory verification.

PowerShell 5 inline native-stderr redirection interrupted an early capture attempt;
separate hidden-process stdout/stderr capture avoids it. A broad static trial also
included ignored historical scratch scripts; final checks exclude `test-results`,
matching source files available in a clean checkout. No lint suppressions were
added. The empty-credential SQL predicate uses length checks to avoid a Bandit
false positive on comparison with an empty password-hash string.

Restricted proof retries are bounded by IP/context quotas before SQL authority
reads, including consumed/expired contexts. Valid TOTP requests retain the shared
account quota without charging their IP twice. Final tests cover this ordering,
strict boolean contracts, hidden-only CLI passwords, empty-credential owner counts
and invitation-path redaction including decoded newlines.

To reproduce the mandatory backend run and regenerate the admin consumer artifacts:

```powershell
./infra/scripts/test-backend.ps1 -PytestArgs @('--require-integration', '--phase3-evidence-dir=test-results/phase8a67-gates', '--junitxml=test-results/phase8a67-full.xml', '-o', 'junit_family=xunit1')
docker compose run --rm --no-deps openapi-export
pnpm --dir frontend types:admin
pnpm --dir frontend contracts:check
```

## Remaining gates

Stage 8a.8 owns actual notification dispatch/country detection; 8a.9–10 own the UI;
8a.11 owns isolated real HTTPS/browser security acceptance; 8a.12–13 own the complete
required ledger, independent review and final handoff. Local WSGI protocol tests
and process races do not establish browser TLS/ingress or production activation.
Hosted CI, independent security review, named owners, owner acceptance and inherited
performance/accessibility/security findings remain open in their existing reports.
