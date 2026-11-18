# Stages 8a.4–8a.5 — Session authority and request guards

Implementation: 2026-11-17; final verification resumed 2026-11-18. Local work under
the owner's explicit request.
[ADR 0020](adr/0020-admin-security-contracts.md) governs the security contracts;
[ADR 0021](adr/0021-bounded-admin-sessions-and-request-guards.md) records concrete
bounds, transaction ordering and spec separation. Earlier phase gates remain open.

## Implemented boundary

The backend now has a durable/Redis session lifecycle, bounded own/owner session
controls, permissions, method registration checks, CSRF, trusted-origin/IP handling,
distributed admission and persistent account lockout. Internal issuance accepts an
already proved identity; it is not a password-only authentication route.

The only default new HTTP operation is **GET /api/v1/admin/auth/csrf**. It returns
the current session's synchronizer token or establishes a bounded pre-auth context.
HEAD returns a bodyless 200 without allocating a context; supplied contexts still
undergo their normal checks. Unknown query parameters fail. No login, TOTP,
bootstrap-owner, invite acceptance or account-management route is shipped here.
Those journeys remain Stages 8a.6–8a.7. Synthetic probe routes exist only in tests.

`ADMIN_ORIGIN` defaults empty: admin requests fail closed with 503 until an exact
HTTPS origin is explicitly configured. No wildcard, credentials, path, query or
fragment is accepted. `ADMIN_DOCS_ENABLED=false` leaves runtime admin JSON docs
unregistered; opt-in requires owner plus fresh step-up. There is no admin Swagger
page. The credential-keyring flag remains disabled by default. These settings do
not create an account or make existing development HTTP a trusted TLS deployment.

## Session authority, rotation and revocation

`services/sessions.py` supplies transaction-composable reservations and clean-session
owning operations. Issuance follows pending SQL → Redis NX → active SQL plus audit.
The caller may set a cookie only after activation returns. A failure cannot turn a
consumed proof/pending row into normal authority. Pending rows expire in five
minutes; active sessions retain their original eight-hour deadline. A process crash
after activation can leave an undelivered, bounded and revocable active session.

The 256-bit bearer is returned only to the trusted caller; SQL and Redis lookups
store its SHA-256 hash. Independent UUID handles support audit and listing. Redis
holds the secret CSRF binding and bounded coarse device/IP/activity fields. Raw user
agents are neither session labels nor audit payloads. Secret-bearing dataclasses
have no revealing repr. Cookie helpers enforce __Host-session, Secure, HttpOnly,
SameSite=Strict, Path=/ and no Domain; max-age cannot exceed absolute expiry.

Atomic existing-only Redis touch enforces 30-minute idle/eight-hour absolute expiry.
Equality at either deadline is expired. Touch cannot recreate deleted state.
Rotation replaces bearer/CSRF, revokes the previous SQL row and clears step-up.
Concurrent rotations have at most one winner. At most 20 unexpired pending/active
reservations are admitted per account. At capacity a new reservation fails closed
until an existing reservation is revoked or expires. Listing is bounded to 20
active Redis-backed entries; its public handles expose no bearer or CSRF.

Every protected request checks current active/enrolled SQL account state, active
registry, generation and absolute deadline, then touches Redis. No account/role
authorization is cached between requests. SQL revocation commits with audit before
best-effort Redis deletion. Generation invalidation revokes every target session,
including the actor's own session, without depending on Redis cleanup. Normal
reads already authorized may finish; sensitive writers must revalidate current
permission/session/step-up under management lock 801001 before account locks and
mutation. Old snapshots cannot commit after a conflicting revocation wins that lock.

Logout is idempotent at the service boundary and records one successful revocation.
Its future HTTP adapter must validate CSRF/Origin first and clear cookies only after
durable return. A valid retained CSRF context can authorize clearing a stale SQL
session, never another capability. Expired contexts can bootstrap fresh restricted
CSRF before cleanup. Redis/SQL uncertainty denies protected authority; there is no
signed-cookie or process-local fallback. SQL audit failure rolls back the transition.

## Guards, quotas and privacy

Each admin method declares a known `@requires` capability. A factory walk checks
all methods, including HEAD/automatic OPTIONS, namespace/blueprint agreement and
mandatory step-up. Request-time checks also deny unknown metadata.
Explicit MethodView HEAD handlers require their own matching GET capability;
custom OPTIONS handlers cannot run credential operations. Unregistered paths and
unsupported methods retain 404/405 before accessing origin/identity dependencies;
their responses still receive all admin privacy headers. Viewer/editor
capabilities in this phase are explicit self-service sets; owners have an explicit
additional management set. No wildcard owner permission or Phase 8b endpoint exists.
Step-up must be strictly younger than five minutes and belongs to the current
SQL session/generation; ordinary login recency is insufficient.

Mutations require exact configured Origin, application/json, bounded body and the
bound X-CSRF-Token before the handler. Pre-auth mutations get the same protection.
Wrong-purpose, consumed, expired, exhausted, disabled or stale-generation SQL
challenges cannot gain normal authority. GET/HEAD reject foreign Origin and
cross-site Fetch Metadata. Automatic OPTIONS advertises methods without CORS or
credential processing. All namespaced responses/errors have no-store/noindex/
no-referrer, deny framing, suppress public validators and strip CORS headers.
Actual nonce-bound admin HTML is Stage 8a.9; this batch serves JSON.

Admin identity defaults to the socket peer; X-Forwarded-For is ignored. Only
code-reviewed exact ADMIN_TRUSTED_INGRESS_PEERS may supply one unambiguous overwritten
X-Admin-Client-IP header. No global forwarded-header middleware is installed, so
public quotas retain their existing socket-IP behavior. The actual private ingress
and cookie/TLS browser boundary still need Stage 8a.11 acceptance.

Shared Redis windows enforce login 10/IP and 5/identity per minute; factor/recovery
10/IP and 5/identity; bootstrap 30/IP; enrolment 10/IP/context; authenticated mutations
60/account. Limit failures return generic 429 with bounded Retry-After. Redis outages,
corruption and capacity failures return generic 503/Retry-After 5. HMAC identities
keep raw emails/IPs out of quota keys. Redis uses fixed hash/index families with
4,096 session/pre-auth/shadow entries and 8,192 quota entries; session/pre-auth
envelopes cap at 2,048 bytes and cleanup touches at most 100 expired entries per call.
There is no unbounded queue or per-attacker Redis key creation.

Five failed proofs lock real accounts for 15 minutes in a serialized SQL/audit
transaction. Unknown identities use bounded shadow counters and the same generic
throttling, without user creation. SQL lockout survives Redis loss. Expiry resets
the count; only the later complete password+TOTP flow may clear failures early.
Redis may conservatively overcount a rolled-back attempt; it never grants authority.
Existing active sessions are not automatically revoked by failed-login lockout.
The helper records lockout/attempt events; provider recipient selection/delivery
remains Stage 8a.8. No credential endpoint is claimed tested before it exists.

Application access logs/problem instances redact invite-token paths, including
malformed slash-bearing paths. Admin request IDs are server-generated. Cookies,
proofs, raw user agents and secret bodies are never recorded by the new helpers.
Reverse-proxy/WSGI access-log configuration still needs the ingress review before
token-bearing HTTP invitation routes ship.

## Contracts and verification

The existing single Flask-Smorest API extension builds separate APISpec/plugin
state. Factory wiring injects blueprints/schemas, preserving six layer contracts.
Immutable per-app exports prevent later factories from changing earlier docs.
`docs/openapi/v1-admin.json` contains only implemented admin operations/components;
the public spec remains unchanged. Admin TypeScript and runtime response rules are
generated separately. Both clients share the bounded fetch/error/validator code in
lib/api/client.ts: public requests omit cookies, admin bootstrap uses only a fixed
relative same-origin path. No arbitrary admin origin, caller cookies or public
server-origin adapter is accepted. UI pages/storage remain later work.

The [evidence manifest](evidence/phase8a/stages8a.4-8a.5/verification.json) records
final focused/full results, source identities and compressed raw artifacts. The
frontend run passes **351 tests in 25 files**; lint, typecheck, both runtime-contract
checks, full formatting and the production build pass. Backend static verification
passes strict mypy on **118 app files**, six import contracts and Bandit. Final
mandatory backend acceptance passes **1,245 tests**, with no failures/skips/xfails
and 68 inherited Flask-Migrate get_engine deprecation warnings, in 725.65 seconds.
All retained Phase 3 quality/cross-process refresh and Phase 4/5/6 requirement
ledgers pass. The final focused run passes **104 tests**, including the inherited
limiter-outage routing regression and a final non-ASCII CSRF-header rejection.
That narrow syntax check followed the green full run; its source provenance is
retained and the complete focused suite and static checks pass on final source.
The earlier failing run is superseded, not erased.
Both specs and generated clients regenerate identically; both runtime contracts
pass their checks. Bash/PowerShell contract scripts and Compose syntax pass.

Failed trials are retained: the initial focused run used incorrect header iteration
and a multiprocessing startup handoff that timed out. Correcting tuple iteration
and using a fresh interpreter with private stdin/stdout synchronization produced the
82-case passing intermediate run. The final independent-process proof keeps Redis
payloads present while SQL revocation commits, proving durable denial across Flask
processes rather than relying on missing Redis state. A static trial found transitive
business imports through extension wiring; factory injection restores all contracts.
An initial mandatory run was stopped during collection to tighten lockout/expiry
checks at activation and fresh step-up checks after dependency waits. A later run
finished with 1,237 passes and one failure: the new origin guard changed an
unregistered admin path from 404 to 503. The routing order is corrected and covered
by focused and inherited regression cases. A temporary approval-review usage limit
prevented stopping that already-failing run; it completed and cleaned its services.

No dependency version or schema migration changes in this batch. Migration head is
still c810001; the development database/roles are not migrated or changed. Prior
image pip advisories and the frontend moderate advisory remain inherited findings;
prior public 404/performance/manual gates, independent security review, real
SSM/SES/TLS activation, hosted CI (no configured remote) and owner sign-off remain
open. No current local subset establishes phase acceptance.

Reproduce from the repository root, sequentially:

```powershell
docker build --target dev -t naijanews-backend:dev backend
./infra/scripts/test-backend.ps1 -PytestArgs @('tests/unit/test_admin_security.py', 'tests/integration/test_admin_sessions.py', 'tests/integration/test_admin_guards.py')
./infra/scripts/test-backend.ps1 -PytestArgs @('--require-integration', '--phase3-evidence-dir=test-results/phase8a45-full', '--junitxml=test-results/phase8a45-full/full.xml', '-o', 'junit_family=xunit1')
docker compose run --rm --no-deps openapi-export
pnpm --dir frontend types:admin
pnpm --dir frontend contracts:check
pnpm --dir frontend lint
pnpm --dir frontend typecheck
pnpm --dir frontend format:check
pnpm --dir frontend test
pnpm --dir frontend build
```

Run the export from backend/ (`python export_admin_openapi.py`) with its installed
environment, or use the tools-profile Compose exporter/`make openapi`. `make types`
now generates both clients. The Windows/Bash check-contracts scripts and future CI
check all six artifacts. Bash isolated tests accept the same pytest arguments.
Do not combine test Compose with development or point truncating fixtures at live
data. Real HTTPS/browser/complete authentication acceptance remains later stages.
