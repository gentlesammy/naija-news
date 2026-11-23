# Milestone 8a — Admin security foundation

> **Status (2026-11-23):** Stages 8a.0–8a.13 are implemented locally. The [acceptance ledger](docs/phase-8a-verification.md) records local outcomes and the [operator handoff](docs/phase-8a-handoff.md) tracks the remaining review, populated rollout, hosted CI and owner decisions.
> **Guidance:** [architecture.md](architecture.md) §§5, 7c, 10, 12, 13 and Phase 8a in §15; [AGENTS.md](AGENTS.md); [README.md](README.md). Structure follows [milestone6_plan.md](milestone6_plan.md).
> **GitHub/CI:** The GitHub remote and hosted CI are **not set up**. Existing workflow definitions and local runners are useful foundations, not evidence of a hosted run. Every implementation stage must be verifiable locally. Remote setup, authorized branch push/PR, required checks and the first green hosted run remain separate actions.
> **Prior gates:** [Phase 7 verification](docs/phase-7-verification.md) and [handoff](docs/phase-7-handoff.md) retain five no-JavaScript dynamic 404 failures, failed mobile Performance targets, manual accessibility review and hosted/owner gates. Earlier API performance and the moderate dependency advisory also remain open. Planning Phase 8a does not waive them or constitute Phase 7 sign-off.

## What this phase delivers

A protected administrative identity and account-management surface: first-owner
bootstrap, invitations, password plus mandatory TOTP login, recovery codes,
server-side sessions, CSRF protection, permissions, step-up authentication,
append-only audit and security notifications. The UI contains login/enrolment,
own-account/session management and owner-only user/invitation management.

Flask remains the authority. Routes stay thin Flask-Smorest schema → service →
schema adapters; services own transactions. Next.js consumes generated admin
contracts through the shared transport and never accesses PostgreSQL/Redis.
The public API remains unauthenticated and compatible with future mobile clients.

Phase 8b owns dashboard KPIs, source management/previews, editorial review,
taxonomy changes, story merge/split, removal workflows and bulk jobs. Do not ship
their mutation routes or inert UI controls in 8a. AWS/TLS provisioning, real SES
activation, optional VPN/IP restrictions and production rollout are separate
operator/deployment work. Local security acceptance still requires real HTTPS.

## Existing implementation to build on

| Foundation observed in this checkout | Phase 8a work |
|---|---|
| Flask factory, app-owned extensions, strict types and six import contracts | Add auth registration/guards without model imports in routes or business imports in core |
| PostgreSQL/Alembic; checkout migration head c650001; development rollout previously recorded at c410001 | Verify actual state in 8a.0; add a new migration after the current head, never edit historical migrations or implicitly upgrade development |
| App-owned Redis and public socket-IP quotas | Add separate session/challenge/admin-limit namespaces; retain existing public quotas and fail-closed behavior |
| CLI, transaction-owning services and commit-only refresh conventions | Reuse service/CLI patterns; identity operations must not manufacture public news arrivals |
| PostgreSQL init creates extensions only | Design a distinct migration owner and restricted runtime role; a superuser cannot prove audit ACL enforcement |
| No accounts/audit/notifications models or services, admin routes, or admin frontend | Implement those domains; filenames in architecture's target tree are not existing code |
| Public OpenAPI and two generated frontend artifacts | Add isolated admin OpenAPI/types/runtime rules; prevent admin operations/components from leaking into the public spec |
| Existing production browser lab and disposable integration runners | Extend/reuse isolation and owned cleanup, adding HTTPS, security fixtures and a restricted database-role test |
| Existing workflow files, no configured remote/hosted execution | Keep local equivalents runnable; extend future workflow checks without claiming CI has run |

Recheck this inventory before implementation. Preserve the current uncommitted
Phase 7 work and historical evidence. No runtime dependencies are installed by
this plan; implementation selects and pins reviewed versions in the existing
dependency mechanism.

## Stage overview and dependencies

| Stage | Deliverable | Depends on |
|---|---|---|
| 8a.0 | Baseline, threat model, security/API decisions and acceptance map | Repository guidance; disposition of prior gates |
| 8a.1 | Account/audit storage, migrations and database privilege boundary | 8a.0 |
| 8a.2 | Password, TOTP encryption/replay and recovery primitives | 8a.0; 8a.1 for persistent proofs |
| 8a.3 | Transactional audit and notification intent foundation | 8a.1 |
| 8a.4 | Redis session lifecycle and authoritative revocation | 8a.1–8a.3 |
| 8a.5 | Default-deny permissions, CSRF, abuse limits and admin contracts | 8a.0, 8a.4 |
| 8a.6 | Login, TOTP, logout, step-up and first-owner bootstrap | 8a.2–8a.5 |
| 8a.7 | Invitations, recovery and protected account management | 8a.6 |
| 8a.8 | Security notification dispatch and country-change detection | 8a.3, 8a.6–8a.7 events |
| 8a.9 | Hardened admin shell, login/enrolment and own-account UI | 8a.5–8a.7 contracts |
| 8a.10 | Owner user/invitation UI and complete account journeys | 8a.7–8a.9 |
| 8a.11 | Isolated HTTPS ingress and real cross-process security proof | 8a.6–8a.10 |
| 8a.12 | Mandatory acceptance, accessibility and security review | 8a.1–8a.11 |
| 8a.13 | Operator handoff and phase acceptance ledger | 8a.12 outcomes, including failures |

Tests accompany each stage. 8a.12 combines evidence; it is not the first security
test. Dependencies describe implementation order, not authorization for live
rollout or parallel agents. Use a feature branch; heavy tests/builds stay serial.

## Stage 8a.0 — Establish the baseline and settle security contracts

**Status:** Delivered locally; the report and ADR linked above settle the route/state,
CSRF, revocation and transaction contracts. Runtime enforcement and security review
remain subsequent stages. The original planning authorization in the steps below is
historical; the explicit 8a.0 implementation request supplies the later authority.

**Goal:** Resolve the authentication state machine and security boundaries before
creating accounts or exposing endpoints.

**Primary files:** This plan, proposed `docs/phase-8a-stage-8a.0.md`, a new ADR using
the next available number, proposed `docs/security/phase-8a-threat-model.md`.

### Steps

1. Record revision, dirty work, runtime versions, migration heads, database roles,
   proxy topology and available local checks. Record prior phase acceptance or
   explicit owner direction to proceed while named gates remain open. Do not treat
   the present planning request as that implementation/sign-off decision.
2. Specify states: anonymous → password-verified challenge → TOTP-verified session;
   invited/enrolling/recovery states have narrow capabilities, never normal admin
   authority. Specify expiry, attempt limits, concurrent consumption and cancellation
   for each challenge. An invite token or successful password alone grants no access.
3. Reconcile architecture's general route rules with its explicit auth routes:
   login/enrolment require declared narrow pre-auth permissions, not an unguarded
   bypass; viewer denial applies to editorial/admin-management mutations, while
   the listed own-session/logout/recovery actions need explicit self-service
   permissions. Keep `@requires(...)` metadata on every admin route. Resolve this
   interpretation in the ADR before coding; any security weakening needs explicit
   approval under AGENTS.md. Do not silently exempt whole URL prefixes.
4. Define CSRF bootstrap before login/invite acceptance: a bounded same-origin
   pre-auth context issues a synchronizer token, required as `X-CSRF-Token` on
   mutations. Rotate binding when authentication changes. Define logout, invalid
   sessions, Origin checking, content types, GET/HEAD/OPTIONS and method rejection.
5. Set endpoint/schema/permission tables for auth, own account/sessions, users,
   invites and recovery. Clarify the architecture's combined endpoint-table rows
   (including owner user-list step-up) without weakening their strict interpretation.
   Specify 401/403/400/429/503 envelopes and safe Retry-After behavior. Password
   changes require appropriate reauthentication; recovery must not bypass TOTP enrolment.
6. Settle PostgreSQL/Redis ordering: durable credential/session generations, atomic
   replay and token consumption, audit atomicity, logout failure and process-crash
   recovery. Revocation must remain authoritative when Redis deletion fails. Define
   the in-flight request boundary and serialize sensitive writes with account changes.
7. Specify keys and trusted identity: AES-GCM versioned key material from SSM in
   production with injected test keys; rotation and missing-key behavior; trusted
   proxy hop rules for admin IPs and a local country database for new-country alerts.
   Never trust arbitrary forwarded headers or make login-time geolocation calls.
8. Record password hashing parameters, offline breached-list provenance/updates,
   token entropy, clock sources, audit redaction, alert delivery semantics and
   explicit local/production provider boundaries. Pin the applicable ASVS revision
   at implementation review and map relevant controls, not an unsupported compliance claim.

**Tests and done when:** State diagrams, route × role × state matrix, threat cases,
transaction/Redis failure semantics, secure local HTTPS plan and acceptance IDs
are reviewable. Ambiguous policy decisions are resolved or marked blocking their
dependent stages. No runtime/security acceptance is claimed by the ADR alone.

## Stage 8a.1 — Add account storage and enforce database privileges

**Status:** Implemented locally; migration c810001 follows c650001. See the current
report for real PostgreSQL round-trip/role tests, rollout limits and actual results.

**Goal:** Persist identity safely and make audit immutability a database guarantee.

**Primary files:** Proposed `models/accounts.py`, `models/audit.py`, model exports,
new Alembic migrations, role provisioning scripts and disposable PostgreSQL tests.

### Steps

1. Add admin users, invites and recovery-code records with normalized unique login
   identity, constrained roles/status, credential generation, encrypted TOTP key
   version, replay state, lockout fields, token hashes and expiry/consumption state.
   Confirm exact fields against 8a.0; never persist clear passwords/invite tokens.
2. Add audit event schema with actor/role snapshot, action/entity, redacted before/
   after, trusted IP, bounded user agent, safe session correlation and request ID.
   Never store raw cookie bearer IDs, TOTP secrets/codes or recovery/invite values.
3. Add durable notification intents if selected in 8a.0, separate from immutable
   audit rows so delivery status changes never update the audit log.
4. Separate schema owner/migrator from non-superuser runtime credentials. Grant
   audit INSERT/SELECT and necessary sequence access, deny UPDATE/DELETE/TRUNCATE,
   ownership and role escalation. Account for PUBLIC/inherited grants. Do not put
   privilege tests behind a superuser connection or silently change development roles.
5. Rehearse populated upgrade/downgrade/upgrade after the actual head (currently
   c650001). Preserve public news/search data and indexes; document backup and
   destructive downgrade limits for identity/audit history and role provisioning.

**Tests and done when:** Real PostgreSQL enforces constraints and audit grants;
runtime SQL cannot alter/delete audit history, while audited transactions can
commit. Populated migration round trips and existing public regressions pass.

## Stage 8a.2 — Build credential and second-factor primitives

**Status:** Implemented locally; pinned primitives, offline corpus/provenance,
keyring validation and durable consumption are covered in the current report.
No full authenticated session or HTTP guard is claimed.

**Goal:** Provide tested primitives without issuing privileged sessions yet.

**Primary files:** Proposed model-free core crypto/password helpers,
`services/accounts.py`, config, pinned dependencies and fixtures.

### Steps

1. Use Argon2id with reviewed parameters and rehash-on-success policy; enforce the
   architecture's minimum 12 characters plus bounded input and an offline bundled
   breached/common-password list. Document provenance/licence and update procedure.
2. Encrypt TOTP secrets with AES-GCM using unique nonces, key IDs and account-bound
   associated data. Reject malformed ciphertext/missing keys; never substitute
   plaintext storage. Inject synthetic secrets in tests; record rotation recovery.
3. Verify TOTP with ±1 time-step allowance and atomic persistent replay prevention
   shared across login and step-up. Test concurrent workers, all accepted offsets,
   time boundaries and rollback; no accepted code may be reused in another flow.
4. Generate ten high-entropy single-use recovery codes, store only hashes, consume
   atomically and invalidate the prior set on regeneration. Display codes once
   through the authenticated/restricted enrolment response, never application logs.
5. Provide comparable unknown-user password verification and bounded failure paths;
   keep detailed reasons in protected redacted audit evidence, not public responses.

**Tests and done when:** Tamper, wrong-key, replay, race, password bounds, breached
password and recovery-consumption tests pass with real persistence where needed.
Pure core helpers do not import models/services or own transactions.

## Stage 8a.3 — Add transactional audit and security-event intents

**Status:** Implemented locally; audit and redacted intent persistence share the
owning transaction, with fenced/limited pending-work recovery. Actual provider/task
dispatch remains Stage 8a.8. Current evidence and failure limits are linked above.

**Goal:** Every security state change has an atomic, redacted record before routes exist.

**Primary files:** Proposed `services/audit.py`, notification-intent service/models,
account service hooks and integration tests.

### Steps

1. Implement `audit.record(...)` as a nested helper that flushes within the caller's
   owning transaction; it never commits independently. Define exactly one logical
   mutation event, with separately named attempt/outcome events where required.
2. Audit login success/failure, TOTP/step-up outcomes, lockout and session changes,
   including unknown principals without adding an account-enumeration channel.
   Failed business transactions leave no success audit; failure attempts use a
   distinct clean transaction when their record is required.
3. Persist alert intent atomically with applicable security events. Define stable
   event/delivery identity, bounded retries and recovery of lost enqueue after
   commit. Email failure must not undo a committed revocation or lockout.
4. Specify how Redis session changes correlate with durable audit events despite
   the lack of a distributed transaction. No successful privileged session may be
   returned if its required durable authentication/audit transition fails.

**Tests and done when:** Commit/rollback/crash and duplicate-intent tests prove
atomic recording, redaction and recoverability. No email is sent in tests.

## Stage 8a.4 — Implement server-side sessions and revocation

**Status:** Implemented locally; see the [current report](docs/phase-8a-stages-8a.4-8a.5.md)
and ADR 0021 for pending/install/activate authority, bounds, race/outage tests and
remaining full-login/HTTPS/deployment gates. No live migration is performed.

**Goal:** Bound authenticated authority across processes and failures.

**Primary files:** Proposed account/session services, model-free Redis helpers,
app extension/config integration and concurrency tests.

### Steps

1. Generate opaque 256-bit session IDs, store server-side session state in a bounded
   Redis namespace and issue `__Host-session` with Secure, HttpOnly, SameSite=Strict,
   Path=/ and no Domain. Never put admin tokens in localStorage or query strings.
2. Enforce 30-minute idle and 8-hour absolute expiry atomically; refreshing idle
   activity cannot extend absolute expiry or revive a deleted session. Rotate IDs
   and CSRF state at login/privilege transitions and invalidate old identifiers.
3. Check active account state and authoritative credential/session generation on
   protected requests. Password, role or 2FA changes revoke all target sessions
   even if Redis cleanup fails; define reauthentication for the acting account.
4. Support bounded own-session listing/revocation and owner revocation with permission
   and step-up. Use safe public session handles, never expose bearer IDs in lists.
   Prevent a concurrent touch/write from resurrecting logout or revocation.
5. Fail closed on unavailable/corrupt Redis or uncertain account state; no signed
   browser-session or process-local fallback. Audit successful transitions and
   reflect failure honestly to callers.

**Tests and done when:** Fake-clock plus real Redis/cross-process tests prove expiry,
rotation, fixation resistance, logout, targeted/all-session revocation and outage
behavior. Old sessions cannot regain access after credential changes.

## Stage 8a.5 — Enforce permissions, CSRF, quotas and admin contracts

**Status:** Implemented locally; the current report records default-deny capability
checks, CSRF bootstrap, quotas/lockout, separate generated contracts and actual
verification. Login/account mutation handlers remain subsequent stages.

**Goal:** Establish the guard every auth/account route must use.

**Primary files:** Proposed `api/v1/admin/`, account schemas/services, factory
registration, separate admin spec export and generated client artifacts.

### Steps

1. Implement fine-grained permission sets for viewer/editor/owner and explicit
   pre-auth/self-service permissions agreed in 8a.0. Guards delegate account reads
   to services, preserving the route/model and core/business import boundaries.
2. Walk all registered admin methods at factory completion; reject missing/unknown
   permission metadata or required step-up declarations. Include generated method
   handling and auth routes; no blanket public/admin-prefix exception.
3. Require the bound CSRF header on all mutations, including pre-auth mutations;
   reject absent/mismatched tokens and invalid origins before side effects. Exclude
   admin from CORS and public response caches, including errors and conditional reads.
4. Add distributed per-IP/per-account login/TOTP limits and 60 mutations/minute per
   authenticated admin. Implement atomic five-failure/15-minute account lockout;
   specify shared counters and race behavior. Preserve public quotas. Source-preview
   10/minute and bulk-job 5/hour contracts stay reserved for Phase 8b.
5. Publish only admin operations in `docs/openapi/v1-admin.json`, with session/CSRF/
   step-up requirements and redacted error schemas. Reuse the single app-owned API
   extension through reviewed spec separation; do not create competing extension
   instances or hand-write frontend response types. Protect/disable runtime admin
   docs as specified by 8a.0, and test cold/repeated factory exports.

**Tests and done when:** Registration fails for an unguarded synthetic route; route
matrix, CSRF, CORS, cache, limit/lockout and spec isolation tests pass. Anonymous,
challenge-only, disabled, expired and stale-generation states are covered.

## Stage 8a.6 — Deliver authentication and first-owner bootstrap

**Status:** Implemented locally; [report](docs/phase-8a-stages-8a.6-8a.7.md) and
[ADR 0022](docs/adr/0022-admin-authentication-and-account-lifecycle.md) record the
journeys, operator procedure, checks and remaining gates. Migration c860001 follows
c810001; no development migration or real account creation is performed.

**Goal:** Complete a secure CLI → enrolment → password/TOTP → session journey.

**Primary files:** Account services, auth schemas/routes, CLI and protocol tests.

### Steps

1. Add the scoped first-owner CLI using hidden input and an audited one-use enrolment
   procedure. Refuse an unsafe bootstrap of an existing installation. Never seed a
   default owner/password or allow a half-enrolled account to authenticate.
2. Implement password login issuing only a short-lived challenge, followed by TOTP
   completion and atomic challenge consumption. Limit attempts and concurrent
   submissions; failure/lockout/unknown-account responses do not reveal existence.
3. Implement auth/me, logout and step-up. Sensitive operations require TOTP verified
   in the preceding five minutes in the current session; record server time and
   revoke proof when credentials/session change. A login code cannot be replayed.
4. Enrol TOTP only after proof of the pending secret and issue ten recovery codes.
   Secure setup values with no-store/no-referrer handling and redacted diagnostics.
5. Test DB/Redis failures between each transition and response; a process crash or
   retry must not mint extra sessions or convert a consumed challenge into authority.

**Tests and done when:** Normal bootstrap/login/step-up/logout and adversarial
cross-process cases pass; password-only or pending-enrolment requests cannot reach
protected resources. No real admin is created by the test suite.

## Stage 8a.7 — Implement invitations, recovery and account safeguards

**Status:** Implemented locally with 8a.6; see the report/ADR above for one-use
proofs, owner safeguards, conservative challenge cancellation, private delivery,
failure recovery and actual local evidence. Provider dispatch, UI, real HTTPS,
independent review, hosted checks and owner sign-off remain subsequent stages.

**Goal:** Manage administrators without weakening the authentication boundary.

**Primary files:** Account/invite schemas/services/routes, recovery CLI and tests.

### Steps

1. Owners with fresh step-up can issue 24-hour single-use invitations; persist only
   token hashes. Acceptance sets password and completes mandatory TOTP before any
   normal session. Define resend/revoke/reinvite and collision handling; simultaneous
   acceptance has one winner. Bound/redact token-bearing URL/access-log handling.
2. Add owner-protected user listing, role change, soft deactivation, 2FA reset and
   session revocation. Validate fields explicitly to prevent mass assignment.
   Every accepted mutation has atomic audit and notification intent as applicable.
3. Serialize last-owner checks and changes using a stable locking strategy. Include
   simultaneous demotions/deactivations, self-change and pending/disabled owners;
   define an owner as usable under the agreed invariant, not merely a role string.
4. Add authenticated password change, own-session controls, fresh-step-up recovery
   code regeneration and one-use recovery entry. A recovery flow grants only the
   capabilities needed to re-enrol, not a normal password-only admin session.
5. Implement owner and operator CLI 2FA reset with immediate session revocation,
   restricted re-enrolment and audit. Document lost-device/sole-owner emergencies
   without emailed password reset or unaudited direct database edits.

**Tests and done when:** Token/recovery/last-owner races, cross-account access,
step-up expiry and Redis-failure revocation pass. Viewers/editors cannot manage
other users; all roles retain only their specified self-service actions.

## Stage 8a.8 — Deliver security notifications

**Status:** Implemented locally. See [verification and operation](docs/phase-8a-stage-8a.8.md)
and [ADR 0023](docs/adr/0023-admin-notification-delivery.md). Migration c880001
follows c860001. Live SES/IAM, enrolment UI and ingress acceptance remain pending.

**Goal:** Owners receive auditable alerts with bounded, recoverable delivery.

**Primary files:** Proposed `services/notifications.py`, thin tasks, provider
adapter/config, templates, offline country resolver and dispatch tests.

### Steps

1. Implement console development and SES production adapters with pinned reviewed
   dependencies. Production uses IAM role credentials; no real AWS/email in tests.
   Keep setup/invite delivery values out of general logs and persisted plaintext.
2. Deliver alerts for invitations, role changes, 2FA resets, lockouts and new-country
   logins to the applicable owners. Determine recipients through authoritative account
   state and event semantics, including a role change affecting the recipient set.
3. Resolve country using a reviewed offline database and trusted client IP policy.
   Define unknown/private IP and first-login baselines; spoofed forwarded headers
   must not create or suppress alerts. Document database licence/update requirements.
4. Dispatch only committed intents, with bounded retry/backoff, deduplication and
   lost-enqueue recovery. Document possible duplicate delivery after provider
   acceptance followed by a crash; do not promise impossible exactly-once email.
5. Reserve event contracts for publisher disable/removal execution in 8b; do not
   implement those workflows. Record real SES verification/IAM/delivery as pending
   environment acceptance until actually configured and exercised.

**Tests and done when:** All 8a event types, recipient selection, redaction, rollback,
duplicates and provider failure/recovery pass with fake providers. Country-change
detection is deterministic and performs no external login-time requests.

## Stage 8a.9 — Build the hardened admin shell and self-service UI

**Status:** Implemented locally. See the [stage report](docs/phase-8a-stages-8a.9-8a.10.md)
and [ADR 0024](docs/adr/0024-admin-interface-and-browser-authority.md) for the
browser request boundary, CSP, self-service flows, and verification evidence.

**Goal:** Make authentication and own-account management usable and accessible.

**Primary files:** Proposed `/admin` layout/login/enrolment/account/session pages,
shared typed transport, admin-generated types, CSP/header integration and UI tests.

### Steps

1. Add admin operations through the established `lib/api/client.ts` boundary with
   credentialed same-origin requests and memory-only CSRF handling. Separate admin
   response rules; never cache or store admin data in local/session storage.
2. Build password → TOTP and invitation/recovery enrolment forms, validation,
   generic auth errors, lockout/backoff and explicit retry. Never auto-resubmit
   sensitive mutations after an uncertain network outcome.
3. Build own-account/password/2FA recovery-code and session controls. Keep generated
   codes visible only for the required one-time interaction; avoid analytics,
   URLs, console logging and unnecessary long-lived client state.
4. Use API identity/permissions for rendering; layout redirects are UX only. Prevent
   protected-content flashes and preserve safe return destinations without open
   redirects. Failed API auth always wins over stale UI state.
5. Add nonce-based strict CSP, frame-ancestors 'none', no-store/noindex and appropriate
   referrer protection on admin routes/errors. Audit Next-generated scripts for
   nonce propagation; no unsafe-inline/unsafe-eval fallback to make a build pass.
   Preserve public-site behavior while testing shared header/config changes.

**Tests and done when:** Component and production browser checks cover forms,
focus/status, password managers/paste, keyboard, expired challenges, CSRF and
outages. No secret/admin payload enters public caches, bundles, storage or logs.

## Stage 8a.10 — Build owner account-management journeys

**Status:** Implemented locally. The [stage report](docs/phase-8a-stages-8a.9-8a.10.md)
records browser journeys, Flask authority checks, and the remaining HTTPS and
human review gates.

**Goal:** Owners can invite and maintain administrators through the guarded API.

**Primary files:** Admin users/invites pages, step-up interaction and E2E fixtures.

### Steps

1. Build bounded user listing, invite creation/status and permitted account actions;
   use generated contracts and safe text. Provide understandable impact/confirmation
   for role change, deactivation and 2FA reset; do not expose Phase 8b controls.
2. Prompt for fresh TOTP when needed without retaining it. Recheck authorization
   and selected target when submitting after step-up; cancellation does nothing.
3. Handle last-owner rejection, stale roles, revoked sessions, expired step-up,
   duplicate submission and network uncertainty. Reauthentication must refresh
   permissions and discard obsolete sensitive state.
4. Verify viewer/editor direct navigation and direct API requests cannot acquire
   owner authority; hiding a button is not authorization.

**Tests and done when:** Owner invite → enrolment → login and user-change/revocation
journeys pass with synthetic users. Keyboard/axe coverage includes dialogs,
validation and failure recovery. Human assistive review is separately recorded.

## Stage 8a.11 — Prove security through isolated HTTPS ingress

**Status:** Implemented and verified in the isolated Linux-client lab. The
[stage report](docs/phase-8a-stage-8a.11.md) records five passing case groups,
six real Chromium journeys, cleanup, and the Windows TLS transport limit.
See [ADR 0025](docs/adr/0025-isolated-https-admin-acceptance.md).

**Goal:** Exercise real browser cookies, CSRF and cross-process revocation.

**Primary files:** Proposed standalone admin acceptance Compose/HTTPS ingress,
Windows/Bash runners, seeded E2E fixtures and evidence scripts.

### Steps

1. Reuse Phase 7 lab patterns, adding owned TLS certificates and trusted test-browser
   configuration. Expose only loopback ingress; app/data ports stay private. Do not
   remove Secure cookies or depend on a browser's HTTP localhost exception.
2. Use disposable PostgreSQL/Redis, a distinct runtime database role, synthetic
   owners and generated keys. Prove fixture guards before any truncation/migration.
   Keep certificates/secrets out of committed evidence; clean only owned resources.
3. Exercise same-origin login/CSRF, cookie flags, nonce CSP, clickjacking denial,
   no admin CORS/cache leakage and public/internal ingress regression matrices.
   Test trusted proxy configuration and reject forged identity headers.
4. Use independent Flask processes to prove TOTP/recovery/invite single consumption,
   immediate session revocation and race-safe last-owner protection. Inject Redis,
   database, worker/provider outages and lost enqueue; require honest fail-closed results.
5. Include enrolment, password change, lockout, step-up timeout, logout, recovery and
   session-expiry browser journeys. Use clock-controlled lower-layer tests for long
   deadlines; do not weaken production durations to accelerate acceptance.

**Tests and done when:** Real HTTPS/browser/cross-process evidence proves the tested
exposure profile and cleanup. Local TLS/SES stubs do not certify production ingress,
SSM/IAM/SES activation or public internet deployment.

## Stage 8a.12 — Enforce local acceptance and review security

**Implementation (2026-11-23):** The mandatory gate inventories and local
outcomes are in the [acceptance ledger](docs/phase-8a-verification.md). See the
[ASVS review](docs/security/phase-8a-asvs.md) for independent and deployment
items that remain open.

**Goal:** Make required security cases impossible to omit silently.

**Primary files:** Mandatory requirement registry, backend/browser runners,
workflow definitions, proposed `docs/phase-8a-verification.md`,
`docs/security/phase-8a-asvs.md` and `docs/evidence/phase8a/`.

### Steps

1. Add parameter-aware required 8a cases to integration and browser evidence,
   rejecting absent cases/services, skips, xfails and missing roles/states. Retain
   Phase 3–6 gates and Phase 7 checks with their actual unresolved dispositions.
2. Walk every admin route/method against anonymous, pre-auth, viewer, editor, owner,
   stale/disabled sessions and fresh/missing/expired step-up. Test CSRF independently
   for each mutation and exactly-one logical audit on each committed state change.
3. Run backend lint/format/strict types/import boundaries, full isolated tests,
   audits and secrets scans; public/admin OpenAPI/runtime validation and generated
   client drift; frontend lint/types/format/tests/build/audit and production E2E.
4. Review the versioned ASVS Level 2 authentication/session controls and local threat
   model with evidence per control. Record actual reviewer and remaining findings;
   automated test coverage is not independent security approval or full conformance.
5. Run axe, keyboard, responsive/zoom and manual assistive checks. Measure login
   hash memory/latency and bounded concurrency on recorded hardware to expose DoS
   risks; set reviewed budgets in 8a.0, never weaken Argon2/security limits to pass.
6. Provide matching Windows/Bash local commands and extend workflow definitions.
   Serialize heavy work, verify owned cleanup and retain revision/source hashes,
   raw results, failed trials and provider/environment limits. Hosted status stays
   pending until GitHub is configured and a real run succeeds.

**Done when:** Every required outcome has reproducible evidence or an explicit
failed/pending disposition. Local passing subsets cannot establish phase acceptance
while mandatory security cases fail or human/hosted gates remain open.

## Stage 8a.13 — Hand off operations and record phase acceptance

**Implementation (2026-11-23):** The [operator handoff](docs/phase-8a-handoff.md)
and [release ledger](docs/phase-8a-verification.md#release-status) record the
bootstrap, recovery and rollout steps and remaining owner decisions.

**Goal:** Another operator can bootstrap, recover and diagnose the admin foundation.

**Primary files:** Proposed `docs/phase-8a-handoff.md`, acceptance ledger, README,
architecture/AGENTS status updates and this plan.

### Steps

1. Document API/permission/session/CSRF contracts, migration and least-privilege
   role setup, local HTTPS, minimal configuration placeholders and startup checks.
   Include dependency/key/country-database provenance and update responsibilities.
2. Provide first-owner and second-owner setup, invite expiry, lost-device recovery,
   audited CLI reset, session revocation, key rotation/backup and compromise response.
   Explain how to recover without granting normal access before TOTP enrolment.
3. Document Redis loss/failure, audit failures, clock drift, notification retries,
   SSM/IAM/SES configuration and diagnostics with no secret logging. Describe app
   rollback separately from destructive schema downgrade and backup restoration.
4. Separate implemented, locally tested, security-reviewed, environment-enabled,
   hosted-verified and owner-accepted states. Carry prior performance/security/
   accessibility findings forward; do not silently rewrite historical evidence.
5. List human actions: resolve D14/D22 (named owners; at least two at launch),
   confirm D20 network restrictions/D21 delivery settings, complete reviews, create
   the intended GitHub repository/remote, authorize feature-branch push/PR, configure
   Actions and required checks/branch protection, obtain first green hosted run,
   then approve phase acceptance. Never push directly to main.

**Done when:** Handoff matches tested behavior and every gate has evidence or a
named pending action. Phase 8b starts only with the required owner decision;
document delivery is not security sign-off.

## Acceptance matrix

| ID | Required evidence | Stages |
|---|---|---|
| P8A-01 | Reviewed state/permission/threat contracts; unresolved policy decisions cannot silently become bypasses | 8a.0, 8a.12 |
| P8A-02 | Populated migration round trip; restricted runtime role cannot UPDATE/DELETE/TRUNCATE audit | 8a.1, 8a.12 |
| P8A-03 | Argon2id bounds/offline password screening; AES-GCM tamper/key-rotation tests | 8a.2 |
| P8A-04 | TOTP ±1 step, replay and concurrent reuse denied across flows/processes | 8a.2, 8a.6, 8a.11 |
| P8A-05 | Ten hashed recovery codes; one-use races; restricted recovery and prior-set invalidation | 8a.2, 8a.7 |
| P8A-06 | Secure cookie, idle/absolute expiry, rotation, logout, fail-closed Redis and durable revocation | 8a.4, 8a.11 |
| P8A-07 | Factory guard plus route × role × authentication/step-up matrix, including self-service boundaries | 8a.5–8a.7, 8a.12 |
| P8A-08 | Pre-auth/session CSRF, no admin CORS, trusted origins/IPs, unchanged public quotas | 8a.5, 8a.11 |
| P8A-09 | Distributed abuse limits, atomic five-failure/15-minute lockout, non-enumerating failures | 8a.5–8a.6 |
| P8A-10 | Audited bootstrap; password alone/pending enrolment never authenticates; five-minute step-up | 8a.6 |
| P8A-11 | Hashed 24-hour invites, concurrent acceptance, no authority before TOTP | 8a.7 |
| P8A-12 | Concurrent last-owner protection and credential/role/2FA change revocation | 8a.7, 8a.11 |
| P8A-13 | Exactly-one logical mutation audit, failure-event redaction, rollback/DB failure safety | 8a.3, 8a.12 |
| P8A-14 | All applicable owner alerts, offline country detection, committed-only delivery and recovery | 8a.8 |
| P8A-15 | Separate admin spec/types, cold/repeated exports and live HTTP contract validation | 8a.5–8a.7, 8a.12 |
| P8A-16 | HTTPS/CSP/nonces/no-store/noindex; no secret/cache/storage leakage; public ingress regressions | 8a.9–8a.11 |
| P8A-17 | Account/owner journeys, permission loss, keyboard/axe/responsive and manual assistive review | 8a.9–8a.12 |
| P8A-18 | Full local/inherited gates, ASVS review, resource budgets, source hashes and owned cleanup | 8a.12 |
| P8A-19 | Reproducible bootstrap/recovery/rollout, real environment verification, hosted run and owner acceptance | 8a.13; human gates pending |

## Stages that can be implemented together

These are review/commit batches, not a request for parallel agents or simultaneous
memory-heavy suites. A local batch can later become a PR when GitHub is configured.

| Batch | Stages | Why they fit | Gate before advancing |
|---|---|---|---|
| A | **8a.0** | Settle ambiguous identity, request and failure contracts first | Reviewed state/route matrix and prior-gate disposition |
| B | **8a.1 + 8a.2 + 8a.3** | Storage, credential primitives and audit intents form the security base | Real PostgreSQL constraints/ACLs, crypto/replay and atomic audit tests |
| C | **8a.4 + 8a.5** | Session authority and request guards must agree before route exposure | Expiry/revocation races, CSRF bootstrap, default-deny and spec isolation |
| D | **8a.6 + 8a.7** | Bootstrap/login/recovery/invites form the complete account lifecycle | All credential/token/last-owner/step-up concurrency tests |
| E | **8a.8** | Complete event delivery once account events are defined | Provider failure/recovery and country/IP trust tests |
| F | **8a.9 + 8a.10** | Shared admin shell, forms and step-up UX support both self/owner journeys | Production build, API-authority checks and accessible interaction tests |
| G | **8a.11** | HTTPS/browser/process boundary deserves a dedicated integration checkpoint | Real cookies/CSRF/CSP, atomic races and owned cleanup |
| H | **8a.12 + 8a.13** | Final verification and handoff share one evidence checkpoint | No failed/deferred gate relabelled as passed |

After A, pure crypto work in 8a.2 can be prepared alongside storage design; its
persistent replay/recovery proof waits for 8a.1. Notification adapters can be
prepared after 8a.3, but final 8a.8 verification waits for real 8a.6–8a.7 events.
F can proceed before or alongside E once D's contracts are stable; G requires both.
Split B/D into smaller commits when useful without skipping their dependency gates.

Keep A and G distinct checkpoints. Do not combine the first schema migration with
an implicit populated deployment, expose authentication before C's guards, call
SES before local provider tests, or combine 8a with Phase 8b operational mutations.
No batch assumes GitHub access, AWS credentials, a live migration or phase approval.
