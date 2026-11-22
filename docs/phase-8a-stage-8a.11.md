# Phase 8a Stage 8a.11 — Isolated HTTPS acceptance

[Milestone 8a](../milestone8a_plan.md) and
[ADR 0025](adr/0025-isolated-https-admin-acceptance.md) describe the mode of
operation and the scope of the evidence.

## Run locally

Use the repository's backend development image, production frontend dependency
image, and pinned host Chromium. The runner starts and cleans up a uniquely
named Compose project. It generates all credentials and chooses a loopback
TLS port. The operator runs the public and admin journeys through that origin.

```powershell
./infra/scripts/verify-admin-stack.ps1
```

```bash
bash infra/scripts/verify-admin-stack.sh
```

Override the local backend development image with `-BackendImage` in PowerShell
or `--backend-image` in Bash. Chromium is installed for the repository's frontend
Playwright package. The runner writes case outcomes and cleanup state under
`backend/test-results/phase8a-https/<project>/evidence.json`.

Hosts that reset local TLS can run the same verification with the pinned
Playwright Linux image. The client shares the owned ingress network namespace,
connects to its HTTPS loopback port, and leaves the host bind limited to
loopback. The runner inspects the port publication in both modes.

```powershell
docker pull mcr.microsoft.com/playwright:v1.64.1-noble
./infra/scripts/verify-admin-stack.ps1 -ContainerBrowserImage 'mcr.microsoft.com/playwright:v1.64.1-noble'
```

The Bash runner accepts `--container-browser-image` with the same image. The
container gets the pinned Playwright JavaScript files from the repository's pnpm
install and the browser-only leaf pin. The host process owns Docker and handles
the expiry fixtures through private subprocess pipes.

## What the runner exercises

- The live port and network attachments of nginx, Flask, Next.js, PostgreSQL,
  Redis, and Celery. The operator path checks the database identity, schema
  head, runtime role, and append-only audit grants.
- Chromium enrolment, login, invitation, recovery, lockout, expired step-up and
  idle session, password change, and logout with the actual Flask API. TLS,
  host-only cookie flags, nonce-protected script rendering, and iframe denial
  are part of the browser checks.
- Public route, admin CORS and origin/CSRF, cache-privacy, and internal ingress
  denials. Flask's audit observations check the trusted peer boundary.
- Concurrent TOTP, recovery and invitation consumption across the independent
  Gunicorn processes, cross-process revocation, and a competing last-owner
  deactivation.
- Fail-closed admin authority during Redis and PostgreSQL faults. Celery beat
  and the worker recover a committed notification after a lost task publish and
  a local provider failure.

Database and cache changes are limited to the owned lab. Formal evidence
enforcement and independent review are Stage 8a.12.

## Local verification

The final Linux-client run exited successfully. It passed all five case
groups, including six real Chromium journeys, 12 route-status checks, 28
internal-path denials, and the public CORS and admin Origin/CSRF/cache checks.
The run used `naijanews-backend:8a8-test` and Linux Playwright 1.64.1 Noble
(`sha256:2f05f8a734509a7b3f26a912639488ee08f58a7b292d14d62271bcff9038768f`).
[Passing evidence](evidence/phase8a/stage8a.11/verification.json)

Across the two Gunicorn processes, each concurrent TOTP, recovery-code and
invitation exchange returned one 200 and one 401. A session revoked through
one process immediately returned 401 through the other. The competing
deactivations returned 200 and 409 with one active owner and one committed
deactivation. The audit IP reflected the ingress peer observed by nginx.
Redis and PostgreSQL failures returned 503, and the failed logout preserved
the session cookie. Celery beat recovered a committed intent with an empty
broker queue. The provider failed once and the intent was sent on attempt two.

Cleanup verified zero lab containers, networks and per-run image tags.
Ruff, ESLint, Prettier, Python/Node syntax checks, and Git whitespace checks
passed. The Linux client used the ingress's loopback socket. Docker inspection
verified the host-side publication and all private service attachments.

The focused Flask run passed 13 cases in a separate disposable PostgreSQL and
Redis project. It exercised clock-controlled deadlines, independent-process
consumption and revocation, lockout, authority failure, and notification
recovery. The test runner removed both services and the project network.

The initial container build found stale route files inherited from the frontend
dependency image. The lab now replaces that source tree before building. One
image export exceeded the runner deadline and the late image tag was removed.
Subsequent Windows runs reached HTTPS readiness but the host TLS connection
failed. Independent local socket checks reproduced the failure with Python,
Node, Schannel and Chromium. A Linux loopback socket verified the generated
certificate and negotiated TLS 1.3.

The first Linux ingress pilot reached the Host-header case. Its Node client
used the changed HTTP Host as the TLS name, so the test now pins TLS identity
to the canonical loopback IP while presenting the alternate HTTP Host. An
initial Chromium run passed three journeys before the deadline fixture
handoff failed. The next run passed step-up expiry and password change, then
hit a separate Playwright HTTP client's trust store after the successful
idle-expiry redirect. The final assertion observes Chromium's own 401.
[Earlier run evidence](evidence/phase8a/stage8a.11/earlier-runs.json)
