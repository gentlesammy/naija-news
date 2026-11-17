# Stage 8a.0 — Admin security baseline and contracts

Date: 2026-11-16. Delivered locally as a design/baseline stage. The owner's explicit
request to implement 8a.0 permits this stage while prior gates remain open; it does
not grant phase sign-off, later implementation, account creation or rollout.

## Baseline observed

| Item | Actual observation |
|---|---|
| Revision | `a93f38f`, `feat(frontend): add phase 7 acceptance and plan admin security` |
| Branch / working tree at start | `feat/phase-4-prerequisites`; clean |
| Git remote / hosted execution | No remote configured; workflow files exist; no hosted execution claimed |
| Host tooling | Python 3.14.7, Node 24.19.0, Docker Engine 29.1.2 |
| Backend pins | Python 3.12 target; Flask 3.1.3, Flask-Smorest 0.47.0, SQLAlchemy 2.1.6; versions read from committed requirements, not a fresh installed-package audit |
| Frontend pins | Next 16.4.3, React 19.3.0, pnpm 9.12.2; Playwright 1.64.1 |
| Checkout migration head | c650001 → predecessor c510001 → c410001 → c430001 → c31a001 → initial migration |
| Live development schema | Read-only `alembic_version` query returns **c410001** |
| Live PostgreSQL role | `naijanews`: superuser, create-role and create-database capabilities all true; unsuitable for runtime audit ACL acceptance |
| Running development services | Frontend, PostgreSQL 16, Redis 7; no API/worker/beat in observed running-container list |
| Admin inventory | No accounts/audit/notifications domain implementation, admin pages/routes or admin OpenAPI spec |
| Existing isolation | Disposable integration and refresh labs exist; Stage 7 ingress is HTTP, strips forwarded headers and denies `/internal/*` |

Development Compose shares PostgreSQL credentials between app and migration
services, publishes ordinary loopback development ports and supplies no admin TLS
or restricted audit role. It is not an admin security acceptance profile. The new
schema must follow the actual checkout head after rechecking it; populated rollout
must first address the pending c510001/c650001 chain with backups and compatible
readers/writers. This stage made no SQL writes, migrations or service restarts.

## Decisions delivered

[ADR 0020](adr/0020-admin-security-contracts.md) settles:

- Authentication states, challenge TTLs/attempts, token entropy and code-consumption
  rules; invitation/recovery never grants a full session before mandatory TOTP.
- A method/capability/role/state/step-up table, including narrow pre-auth and
  self-service capabilities. Every admin route remains declared and default-deny.
- Same-origin pre-login CSRF bootstrap, cookies, methods, status/problem responses,
  rate/lockout policy, exact expiry boundaries and bounded resource budgets.
- PostgreSQL/Redis authority and crash ordering, durable session registry/generation,
  mutation lock ordering, last usable owner protection and the in-flight read limit.
- Crypto/key rotation, audit redaction/privileges, offline password/country data,
  trusted proxy identity and committed notification intents with bounded delivery.
- Local HTTPS proof, admin/public spec separation and ASVS 5.0.0 review scope.

[The threat model](security/phase-8a-threat-model.md) maps adversarial cases to the
plan's P8A-01–P8A-19 acceptance IDs and owning implementation stages. Actual crypto,
runtime route registration, test registries and independent security review remain
future implementation work. No security default was relaxed to resolve the general
policy wording; explicit architecture self-service/auth routes supply its scope.

## Gate disposition and next implementation

| Gate | Disposition |
|---|---|
| Stage 8a.0 baseline/contracts/threat cases | Delivered; documentation consistency and source manifest checks recorded locally |
| Exact route/state/transaction policy | Settled in ADR 0020; implementation must prove it |
| Password corpus and crypto library pins | Select/licence/hash before shipping 8a.2; not blockers for storage design |
| Country corpus/provider adapter | Select/licence/hash and update ownership before shipping 8a.8 |
| Runtime ASVS/security review | Pending 8a.12; no conformance claim |
| Real SSM/IAM/SES/TLS/owner identities | Pending environment/operator gates; synthetic fixtures only in local acceptance |
| Prior correctness evidence | Historical 1,121 backend / 347 frontend tests and seven axe scans; not rerun or relabelled as new results in this documentation stage |
| Prior failures | Five dynamic no-JS 404 cases, mobile Performance 68–80, earlier API performance/resource findings and moderate minimatch advisory remain open |
| Manual / hosted / owner approval | Pending; no GitHub remote, PR, push or hosted run performed |

Next is Stage 8a.1 storage and privilege-boundary implementation when requested.
It must use real restricted PostgreSQL runtime credentials in disposable tests,
retain the existing import boundaries and migration chain, and leave populated
development rollout separately reviewable. Independent identity/audit/schema
implementation is not evidence that earlier phase release blockers are cleared.

## Verification and reproduction

This stage changes documentation only. Review used repository source, metadata-only
live queries, host versions, Docker running-service inventory and official OWASP
references linked in the ADR. It did not need to rerun expensive backend/browser
suites or install security dependencies.

From the repository root, read-only checks used:

```powershell
git status --short
git log -1 --format="%h %s"
git branch --show-current
git remote -v
python --version
node --version
docker version --format '{{.Server.Version}}'
docker ps --format '{{.Names}} {{.Image}} {{.Status}}'
docker compose exec -T postgres psql -U naijanews -d naijanews -At -c 'SELECT version_num FROM alembic_version' -c 'SELECT current_user, rolsuper, rolcreaterole, rolcreatedb FROM pg_roles WHERE rolname = current_user'
rg -n '^revision|^down_revision' backend/migrations/versions -g '*.py'
git diff --check
```

The explicit database/user above is the observed development target for read-only
metadata, never a fixture URL. Do not use it with truncating tests. Initial nested
shell quoting produced no metadata output; the direct psql calls above established
the recorded schema/role facts. Windows sandbox initialization required approved
execution outside the sandbox. No environment values or credentials were printed.

[Baseline evidence](evidence/phase8a/stage8a.0/baseline.json) records the starting
revision, observed metadata, source hashes and validation outcomes. Source hashes
identify this uncommitted documentation snapshot; they are not a security test pass.
