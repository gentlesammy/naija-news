# ADR 0020: Admin identity, request security and durable revocation

Date: 2026-11-16. Status: Stage 8a.0 design settled for implementation; runtime
verification and independent security review pending. Scope: Phase 8a only.

## Context and authority

[Stage 8a.0](../../milestone8a_plan.md) requires concrete contracts before storage
or routes are added. The owner's request to implement 8a.0 authorizes this baseline
while the [Phase 7 gates](../phase-7-verification.md) remain open. It does not accept
Phase 7 or authorize 8a.1, a live migration, account creation or deployment.

Architecture §7c's general viewer-mutation restriction describes management and
editorial actions. Its explicit self-session/logout/recovery endpoints necessarily
permit self-service mutations. Likewise, its explicit login/invite endpoints are
pre-authenticated operations, not unrestricted admin endpoints. We implement these
existing distinctions as named capabilities. Every admin route still requires
`@requires(...)`; no auth prefix is exempt. Owner-management operations retain
`@requires_step_up`. These clarifications do not reduce the specified protections.

## Identity and challenge states

```mermaid
stateDiagram-v2
    [*] --> Anonymous
    Anonymous --> Preauth: same-origin CSRF bootstrap
    Preauth --> PasswordVerified: valid password
    PasswordVerified --> Authenticated: unused valid TOTP
    Preauth --> Enrolling: invite/bootstrap exchange
    Preauth --> Recovering: password plus unused recovery code
    Recovering --> Enrolling: restricted factor replacement
    Enrolling --> Anonymous: confirm new TOTP and receive recovery codes
    Authenticated --> StepUp: fresh unused TOTP
    StepUp --> Authenticated: five-minute deadline
    Authenticated --> Anonymous: logout/revocation/expiry
```

All challenges are server-side, random 256-bit values with hashed identifiers,
purpose/account/credential-generation binding, explicit expiry and atomic one-use
consumption. Store authoritative consumption in PostgreSQL; Redis may hold bounded
ephemeral context but cannot resurrect a consumed challenge after reset. Renewing
a challenge cancels its predecessor for that browser flow. No full session is
issued at password verification, invitation exchange or recovery-code acceptance.

| Context | Lifetime and attempt bound | Authority |
|---|---|---|
| Pre-auth CSRF context | 10 minutes absolute; no renewal by activity | Bootstrap/login/invite/recovery entry only |
| Password challenge | 5 minutes absolute, at most 5 failed verifications | TOTP completion only |
| Invite/bootstrap enrolment context | 10 minutes absolute, at most 5 failed confirmations; never beyond invite expiry | Confirm assigned enrolment only |
| Recovery context | 10 minutes absolute, at most 5 failed confirmations | Replace own factor and confirm TOTP only |
| Full session | 30 minutes idle, 8 hours absolute | Current account's exact permission set |
| Step-up proof | Strictly younger than 5 minutes | Only the current session and credential generation |

Challenge exhaustion requires a new entry flow; successful password verification
does not clear factor failures. Failed login/TOTP/recovery proofs share an account
failure counter: five failures lock for 15 minutes. Unlock expiry resets the failure
window; a complete password+TOTP login resets failures. Unknown accounts use a
bounded shadow counter keyed by HMAC of normalized identifier, never a new user row.
Concurrent consume/cancel/reset tests are mandatory. Expiry boundaries use UTC
server time, not browser timestamps; equality at the deadline is expired.

## Route, role and state contract

All paths below are relative to `/api/v1/admin`. `self` means an authenticated,
active, enrolled account acting only on itself. Permission sets are explicit;
owner inherits normal viewer/editor capabilities, not a wildcard permission.
`SU` always means fresh TOTP entered specifically for step-up, not login recency.

| Method / path | Declared capability | Allowed state/role | SU |
|---|---|---|---|
| GET `/auth/csrf` | `auth.bootstrap` | anonymous or restricted context; full session returns its own token | No |
| POST `/auth/login` | `auth.password` | pre-auth only | No |
| POST `/auth/totp` | `auth.complete` | matching password challenge | No |
| POST `/auth/enrolment/confirm` | `auth.enrol` | matching invite/bootstrap/recovery context | No |
| POST `/auth/recovery` | `auth.recover` | pre-auth; password plus recovery code | No |
| POST `/invites/{token}/accept` | `invite.accept` | pre-auth plus valid single-use invite | No |
| GET `/auth/me` | `account.read_self` | self, all three roles | No |
| POST `/auth/logout` | `session.logout_self` | full or restricted context; stale context may only be cleared | No |
| POST `/auth/step-up` | `account.step_up` | self, all three roles | No; this produces proof |
| GET `/auth/sessions` | `session.list_self` | self, all three roles | No |
| DELETE `/auth/sessions/{id}` | `session.revoke_self` | self, only own target | No |
| POST `/auth/password` | `account.change_password` | self, current password required | Yes |
| POST `/auth/recovery-codes` | `account.recovery_codes` | self; replaces whole set | Yes |
| GET `/users` | `admin.list` | owner | Yes |
| POST `/users/invites` | `admin.invite` | owner | Yes |
| GET `/users/invites` | `admin.list_invites` | owner | Yes |
| DELETE `/users/invites/{id}` | `admin.revoke_invite` | owner | Yes |
| PATCH `/users/{id}` | `admin.manage` | owner; allowlisted role/active/reset-factor fields | Yes |
| GET `/users/{id}/sessions` | `admin.list_sessions` | owner | Yes |
| DELETE `/users/{id}/sessions/{session_id}` | `admin.revoke_session` | owner | Yes |

The newly specified paths complete the architecture's flows; they are not yet
registered. Phase 8b permissions (sources, review, removals, jobs, dashboard, audit
viewer) are reserved names with no 8a routes. List endpoints use bounded cursors,
default 20/max 100. A PATCH requests one logical operation; no arbitrary model
fields, plaintext secrets, bulk account edits or hard delete. Invite resend
atomically revokes the old token and creates a new invitation through POST.

For every method, tests cover anonymous, wrong-purpose challenge, enrolling,
recovering, viewer/editor/owner, other-account target, disabled account, stale
generation, expired session and missing/expired SU. Self-service is the only
viewer mutation category. All management mutations deny viewer/editor with 403.
Factory inspection rejects missing/unknown capabilities and missing required SU,
including auth routes and auto-generated HEAD/OPTIONS method handling.

## CSRF, cookies, methods and errors

GET `/auth/csrf` is no-store, same-origin, creates no privileged authority and
issues a synchronizer token bound to a separate `__Host-admin-preauth` Secure,
HttpOnly, SameSite=Strict, Path=/ cookie with no Domain. Bound request counts and
TTL prevent unbounded bootstrap allocation. A full session receives its existing
session-bound CSRF token instead. Tokens are random 256-bit values, delivered in
the response body and held in browser memory; authentication changes rotate them.

Every mutation, including login, invite acceptance and logout, requires the exact
trusted Origin and `X-CSRF-Token`, appropriate context and JSON content type.
Missing/null/cross-origin Origin is rejected for mutations. No Referer fallback.
GET/HEAD reads reject a supplied foreign Origin and browser cross-site Fetch
Metadata; non-browser reads without Origin still require their normal capability.
No admin CORS headers on success, errors or OPTIONS. Unsupported methods return
405; OPTIONS exposes no credentials or permissive CORS. HEAD mirrors authorized
GET status/headers with no body; it cannot create a bootstrap context.

The full cookie is `__Host-session`, 256-bit opaque ID, Secure/HttpOnly/Strict,
Path=/, no Domain. Cookie expiry cannot exceed original absolute expiry. Logout
clears cookie and context only after authoritative revocation commits (an already
expired/revoked context is idempotently clearable). Bad CSRF never performs logout.

All admin responses/errors use no-store, noindex and no-referrer. Success retains
`{data, meta}`; errors use existing RFC 9457 problem handling: 400 malformed bounded
input/invalid challenge, 401 absent/invalid session or generic failed credential
proof, 403 CSRF/permission/step-up required, 409 last-owner/state conflict, 415 wrong
content type, 429 quota/temporary lockout, 503 dependency failure with Retry-After 5.
Unknown/disabled/locked identifiers have the same outward credential-failure
shape and applicable shadow throttling; no existence-specific status/message.
Generic lockout is surfaced by the same throttling policy for shadow accounts.
Retry-After on 429 is remaining bucket/lock deadline, at least one second.
Never automatically retry a secret-bearing mutation after an uncertain result.

## Passwords, cryptography and capacity budgets

Choose Argon2id v19, m=19456 KiB, t=2, p=1, random 16-byte salt, 32-byte output as
the initial code-controlled minimum. This meets the published [OWASP minimum](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html).
Accept 12–128 Unicode code points, at most 1024 UTF-8 bytes, with no trimming,
case folding or silent truncation of passwords. Use an offline bundled common/
breached list; never send passwords to an external API. Dummy unknown-user hashes
use the same parameters. Rehash only on successful proof; no periodic reset rule.

Implementation starts with at most two concurrent Argon2 operations per process,
no unbounded queue, and an acceptance target of p95 <=1s at concurrency 1 and 2,
with <=128 MiB added RSS per process on recorded test hardware. Exhaustion returns
generic 503. Budgets are proposed performance gates, not measured outcomes; failure
requires capacity review, not reducing the security floor. Rate limits run first.

TOTP uses 30-second steps, six digits, HMAC-SHA1 and ±1 step; an account-row lock
plus durable last-consumed counter accepts only a matching counter strictly above
the stored value. Shared consumption covers login, enrolment and SU; using a future
step may temporarily preclude the next code. Recovery tokens have 128-bit entropy
each, ten per set, SHA-256 hashes, generation binding and atomic single-use updates.
Invitation and challenge tokens have 256-bit entropy and hashed database lookups.
Session public handles and audit correlation values are independent of bearer IDs.

AES-256-GCM uses a random unique 96-bit nonce per encryption, authenticated version/
account/purpose data and explicit key ID. Config validates a 32-byte key and a
versioned decrypt keyring. Production loads a reviewed SSM SecureString keyring
via instance IAM into config; tests inject synthetic keys, local use is explicit
private configuration. No AWS lookup in core/helpers or per login. Missing keys
fail startup; unknown/corrupt record keys fail closed. Rotation deploys old+new
decrypt keys, switches new encryption, re-encrypts in bounded audited batches,
verifies completion/backups, then retires old keys. No silent key generation.

## Durable authority and transaction ordering

PostgreSQL owns users, credential generation, consumed proofs, last-owner locking,
session registry (hashed bearer lookup, safe handle, generation, absolute/revoked
timestamps), immutable audit and notification intents. Redis owns secret session
payload, idle expiry, CSRF binding and distributed quota/ephemeral data. Both must
agree for authority. Never cache account/generation validation across requests.

Login consumes the password challenge/TOTP and reserves a pending registry row in
one owning transaction. After commit install a bounded Redis payload with SET NX;
then recheck account generation and activate the registry row with the one logical
login-success audit in a second transaction. Only after activation commits may a
cookie be returned. Any failure yields no successful login response; pending rows
expire after five minutes, orphan payloads have TTLs, active-but-undelivered
sessions remain bounded and revocable. Never pretend SQL and Redis form one atomic
transaction or reuse a consumed proof after a crash.

Every protected request checks active registry/account/generation and Redis idle/
absolute validity. Logout/revoke commits registry invalidation and audit first,
then removes Redis payload best-effort. Role/password/2FA/deactivation increments
the target's durable credential generation and invalidates all its sessions in
the same audited transaction, including its current one. Re-login issues a new ID.
No revocation depends solely on Redis deletion. Redis failure always denies access.

Sensitive writes lock and revalidate the actor, session and target within their
owning transaction. All account-management changes acquire a fixed admin-management
transaction advisory lock before ordered account locks; all account status/factor
writers, including CLI, follow it. Last-owner checks count active TOTP-enrolled
owners and reject changes/reset that would leave zero usable owners. Bootstrap is
serialized with these writers; an existing installation uses audited recovery,
never another first-owner shortcut. A sole usable owner's routine factor reset is
rejected; emergency CLI recovery must atomically install/confirm its replacement
while preserving that invariant. Public GETs never repair identity state.

Revocation is effective for authorization decisions after its SQL commit. An
ordinary read authorized earlier may finish; there is no promise to retract bytes
already sent. Sensitive writes recheck under shared lock ordering, so an old
authorization snapshot cannot commit a mutation after a conflicting revocation.
Audit failure rolls back its business transition; failed attempts are recorded in
a separate clean transaction, not as successful mutations. Uncertain failures
return 503. Successful business state and its one logical mutation audit share a
transaction; lower-level attempt events have distinct action IDs.

## Abuse limits, identity and notifications

Use distinct `admin:v1:*` Redis namespaces, bounded keys/TTL and atomic counters.
Initial ceilings: login 10/minute per trusted IP and 5/minute per normalized
account/shadow identity; factor/recovery confirmation 10/minute per IP and 5/minute
per account/context; bootstrap 30/minute per IP; enrolment/invite entry 10/minute
per IP/context; authenticated mutations 60/minute per admin in addition to relevant
factor limits. Fixed-window boundaries and lockout races require explicit tests.
The 15-minute lockout is durable; Redis loss cannot clear it. Never fall back to
process-local limits. Existing public quotas and their socket identity stay intact.

Default admin IP is socket peer only. The future HTTPS ingress may overwrite a
dedicated client-IP header, but Flask may honor it only from the explicitly
allowlisted ingress peer on a private network with no direct-port bypass. Reject
ambiguous/malformed values. Do not install global forwarded-header trust that
changes public limiter semantics. Without a verified ingress, aggregate socket-IP
limits and report country unknown; never infer country from an untrusted header.

Audit is append-only under a non-owner, non-superuser runtime role with no inherited
UPDATE/DELETE/TRUNCATE or schema-ownership capability. Migration ownership is a
separate credential. No identity tokens, secrets, codes, passwords or raw session
bearer identifiers appear in before/after values, logs, traces or audit records.
Bound text and redact invite-token path segments at every proxy/app/access logger.

Persist notification intent with the event; enqueue after commit, recover pending
intents by a bounded sweep, retry at most five times over 24h with backoff, then
retain a failed state for operator review. Delivery is at-least-once with stable
event IDs; provider acceptance followed by crash may duplicate email. Recipients
are the deduplicated union of active enrolled owners immediately before/after the
event, checked for current deliverability at send time. Removed owner alerts are
security notices, never new access invitations. An owner inviting someone creates
separate owner alert and private invite delivery; plaintext invite tokens are never
general audit payloads. If durable retry needs the invitation link, encrypt that
short-lived delivery payload with a distinct purpose/key and delete on expiry/send.

Console development delivery logs only redacted event summaries. Tests use an
in-memory mailbox; a local private capture tool may display one-use invite links
explicitly without putting them in application logs. Production SES uses IAM roles.
Country lookup uses a versioned offline database; first successful country sets
baseline, changed known country alerts, unknown/private IP neither alerts nor
replaces the last known country. Dataset unavailable in production is a failed
configuration gate; login does not call a geolocation service.

## HTTPS, frontend and verification boundaries

The future standalone lab adds generated, uncommitted test certificates and an
explicitly trusted test-browser CA to Phase 7 isolation patterns. Only nginx exposes
loopback TLS. Secure cookies stay mandatory; no HTTP-localhost cookie exception or
global TLS-verification bypass counts as acceptance. Preserve `/internal/*` denial.
API authorization stays authoritative when Next layout checks or UI state fail.

Admin HTML/API/errors are never cached. Nonce-bound necessary framework scripts
are the only permitted inline script form; no unnonced inline script, unsafe-inline
or unsafe-eval allowance. This clarifies architecture's nonce CSP requirement.
Use no-store/noindex/no-referrer, frame-ancestors 'none', memory-only CSRF and no
admin local/session storage. Never forward session cookies to arbitrary origins.

Use the existing single app-owned Flask-Smorest API extension; separate admin
operations/components in an independently exported spec before serving docs.
Runtime admin spec/docs default disabled; if enabled, require owner+SU, no-store
and no CORS. Generate admin TS/runtime response rules separately through the shared
client transport. Public spec and caching remain unchanged. Test cold/repeated
factories and no cross-spec component leakage in 8a.5.

Pin the review target to [OWASP ASVS 5.0.0](https://github.com/OWASP/ASVS/releases/tag/v5.0.0),
Level 2 authentication/session/access-control and relevant cryptography/logging
controls. A versioned exact control-ID checklist belongs to 8a.12; no compliance or
independent review is claimed now. [Threat cases and acceptance mapping](../security/phase-8a-threat-model.md)
are mandatory inputs for each implementation stage.

## Explicit follow-up gates

8a.2 must select and pin crypto dependencies and a licensed offline password corpus
with provenance/hash before shipping password validation. 8a.8 must select a
licensed offline country dataset/provider adapter with provenance, update ownership
and synthetic tests. These supply-chain choices block shipping their dependent
feature, not storage/audit design. Real SSM key IDs/IAM, SES identity, trusted ingress
addresses, owner identities and D20 optional restrictions remain environment gates.
No AWS resource, remote, user or production key is created by this decision.
