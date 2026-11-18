# ADR 0021: Bounded admin sessions and default-deny request guards

Date: 2026-11-17. Implements ADR 0020 for Stages 8a.4–8a.5. Local verification
and limits are in [the stage report](../phase-8a-stages-8a.4-8a.5.md).

PostgreSQL owns session registry state, credential generations, lockout and audit.
Redis owns ephemeral payloads, CSRF binding, idle activity and distributed limits.
Both must agree; neither browser cookies nor cached role claims grant authority.

Session issuance composes a pending SQL reservation with consumed proofs, installs
a new 256-bit bearer under its hash using Redis NX semantics, then activates SQL
with the success audit. Pending reservations expire at five minutes. Only committed
activation can return a usable cookie. Uncertain installation/activation returns
no privileged success. Active-but-undelivered sessions are bounded and revocable.
Issuance helpers are internal; HTTP credential consumption remains Stage 8a.6.

Each account has at most 20 unexpired pending/active registry reservations. Listing
returns at most 20 active Redis-backed sessions, using independent public UUID
handles, coarse device labels, IP and last-seen time. It exposes no bearer or CSRF.
Historical SQL records are not a Redis capacity mechanism. Operator retention of
registry/audit history remains a separate operational decision. At the account
cap, login fails closed until revocation or expiry frees a reservation.

Redis families use a fixed hash plus sorted expiry index: 4,096 session entries,
4,096 pre-auth entries, 8,192 fixed-window quota entries and 4,096 shadow-failure
entries. Encoded session/pre-auth envelopes cap at 2,048 bytes. Each call reaps at
most 100 expired fields. Admission fails closed at capacity; no attacker-provided
identity creates an unbounded Redis key namespace. Global key TTLs bound orphan
families. Atomic touch updates only existing sessions, respects the original
eight-hour absolute deadline and cannot undo deletion. Pre-auth contexts cannot
renew their ten-minute absolute lifetime. Credentials/CSRF never enter key names.

Every protected request re-reads current SQL account/registry/generation state,
then touches existing Redis state. Ordinary reads authorized before revocation
may finish. Sensitive writers must revalidate current permission and step-up in
their owning transaction after acquiring management lock 801001, before account
locks and mutation. SQL revocation/generation changes commit with audit before
best-effort Redis cleanup. Redis loss cannot restore authority. Rotation replaces
the old registry row, bearer and CSRF atomically at activation and clears step-up.

Owner management and sensitive self-service capabilities require fresh step-up;
viewers/editors retain only the named self-service capabilities in this phase.
Phase 8b permission names and routes are not exposed. A factory method walk rejects
missing/unknown capability metadata, mismatched methods/namespaces and missing
required step-up. Automatic OPTIONS inherits the validated registration, returns
only method metadata and no CORS credentials. HEAD is guarded like GET; anonymous
CSRF HEAD returns a bodyless 200 without allocating state or issuing cookies.
An explicit MethodView HEAD handler must declare the same capability as GET;
custom OPTIONS handlers are rejected. Unmatched routes/methods retain 404/405
without accessing identity dependencies, while receiving the admin privacy headers.

Admin requests need a configured exact HTTPS ADMIN_ORIGIN. Empty configuration
fails requests closed with 503. Mutations require its exact Origin, JSON and the
context-bound CSRF header; no Referer fallback. Foreign Origin/Fetch Metadata is
rejected on reads too. Socket peer is the default client identity. Only explicitly
reviewed exact ingress peers may supply the single overwritten X-Admin-Client-IP
header; malformed/multiple values fail closed. No global ProxyFix is installed.
Actual proxy/TLS trust still needs the Stage 8a.11 network proof.

Separate Redis windows enforce the ADR login/factor/bootstrap/enrolment ceilings
and 60 mutations/minute per authenticated account. HMAC-derived identities avoid
plaintext email keys and are shared across processes. Five failed proofs lock SQL
accounts for 15 minutes, using the shared management/account lock; shadow identities
receive the same generic throttling. Unknown identities never create users.
Expired lockouts reset the count; only a complete future password+TOTP login may
clear failures early. SQL rollback may leave conservative extra shadow throttling;
it can never create authority. Existing authenticated sessions are not implicitly
revoked by a failed-login lockout. Account credential/status writers own revocation.

The existing single Flask-Smorest API extension builds independent APISpec/plugin
state for public/admin registrations and keeps immutable per-app exports. Factory
wiring injects blueprints/schemas into the extension, retaining all six import
contracts. Public operations/components remain byte/content compatible. Runtime
admin JSON docs default off; opt-in requires owner + fresh step-up and no-store.
No unauthenticated admin Swagger page is installed. Separate generated TypeScript
and runtime rules use the same bounded frontend request/response machinery;
public requests omit cookies and admin requests use fixed same-origin operations.

All admin success/error/HEAD/OPTIONS responses are no-store/noindex/no-referrer,
without public validators or CORS. JSON uses a deny-all/frame-denying CSP; nonce
HTML work remains Stage 8a.9. Invite acceptance paths are redacted in application
access logs and problem instances, and admin request IDs are generated server-side.
Proxy/WSGI access-log redaction and real HTTPS remain deployment acceptance work.
No real account, development migration, provider call, remote or hosted acceptance
is implied by these foundations.
