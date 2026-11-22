# ADR 0022: Authentication, enrolment and protected account management

Date: 2026-11-22. Implements Stages 8a.6–8a.7 under ADRs 0020–0021.
Local verification and outstanding gates are recorded in the
[stage report](../phase-8a-stages-8a.6-8a.7.md).

## Proofs and authority

Password login creates a five-minute SQL challenge and rotates the bounded
pre-auth cookie/CSRF context. It grants no session. TOTP completion takes management
lock 801001, checks the account/generation/deadline/attempt count, consumes the
challenge and persistent TOTP counter, resets completed-login failures, and reserves
a pending session in the same transaction. The existing Redis-install/SQL-activate
protocol then records login success before the HTTP adapter may issue a cookie.
Login itself grants no step-up. Step-up consumes another unused TOTP counter and
stores server time on the current SQL session; equality at five minutes is expired.

SQL proof consumption is never reversed because a Redis operation or response
fails after commit. A failed reservation rolls back consumption. Failed Redis
installation or activation leaves a consumed proof and a bounded pending session,
with no usable cookie returned. A new login is required after uncertainty.

Enrolment returns recovery codes once and returns the user to anonymous state.
It never creates a normal session. Login subsequently requires password and an
unused TOTP. All JSON mutations use the existing exact-origin/CSRF/quotas and reject
query parameters. Every registered method retains explicit capability metadata.
Restricted TOTP/enrolment requests consume bounded IP/context quotas before SQL
proof reads, including consumed/expired/wrong-purpose contexts. Valid login TOTP
requests additionally share the account factor quota without charging the IP twice.

## Pending factors and recovery

Migration **c860001 after c810001** adds a nullable encrypted factor/key-ID pair to
`admin_challenges`. No historical migration is changed. Pending secrets use the
existing account-bound AES-GCM keyring and never replace a confirmed factor before
proof of the new secret. Downgrade cancels enrolment challenges, drops only these
pending fields and preserves enrolled account credentials and password challenges.
Apply this migration before running the new readers/writers; development rollout
remains a separate operator action.

The one-use bootstrap/operator-reset ticket is exchanged through the new
`POST /auth/enrolment/start` with the existing password and a pre-auth CSRF context.
This uses the narrow `invite.accept` capability and returns a fresh enrolment
context. The raw ticket is not a browser session or an enrolment-confirmation
capability. Tickets last ten minutes; exchange cannot extend their SQL deadline.
Invite enrolment cannot extend the invitation's original 24-hour expiry.

Password plus a single-use recovery code revokes existing sessions and creates only
a restricted replacement-factor context. The old confirmed factor remains in place
until atomic confirmation of its replacement; this preserves the last usable owner.
Confirmation revokes sessions again, consumes the new TOTP counter, replaces the
recovery set and records the reset/owner-alert intents. Ordinary login may still
prove the old factor before replacement. Starting a new account proof cancels
other outstanding challenges for that account; credential changes cancel all of
them. This deliberately chooses conservative account-wide cancellation over
retaining overlapping enrolments in different browsers.

Routine owner/operator factor reset moves the target to pending enrolment,
invalidates all its sessions and old recovery codes, and returns a ten-minute
one-use ticket. It rejects resetting a sole usable owner. An explicit emergency
CLI command generates a replacement in a private terminal, requires its TOTP
proof, and atomically replaces the factor while retaining the active owner.
It invalidates sessions/challenges/recovery codes and records the reset and alert
intents; it does not issue a browser session or change the password.

## Management and audit

All owner reads require fresh step-up. All sensitive services recheck current
session, role and permission under management lock 801001 before mutation. Explicit
owner session paths require owner authority and step-up even when the target is
the acting account. User/invite lists use signed ten-minute keyset cursors bound
to actor, credential generation and list kind, default 20 and maximum 100 rows.

PATCH accepts exactly one of role, active boolean or reset-factor true. No model
mass assignment or hard deletion is available. Management serializes usable-owner
checks with bootstrap, recovery and credential writers. Pending/disabled owners do
not satisfy the invariant. Self-demotion/deactivation revokes the acting session
and is permitted only when another active enrolled owner remains.
Boolean fields retain explicit OpenAPI types and reject JSON strings/integers;
empty credential fields do not count as another usable owner. CLI passwords are
read only from the hidden confirmation prompt, never from a password argument.

Invites store only token hashes, expire after 24 hours and have one SQL acceptance
winner. Reissuing for the same identity revokes previous unused invites and pending
enrolment authority. Active/disabled identity collisions require an explicit account
decision; they never silently create or overwrite an account. Accepted invitations
cannot be revoked retroactively; the owner must manage the resulting account.
Tokens are returned once through the guarded response for private delivery; no
email/provider is activated in this batch. Existing app error/access-log redaction
covers token-bearing acceptance paths. Proxy/WSGI log policy remains a deployment
gate, as specified by ADR 0021.

Each committed logical change has its named audit record. Distinct lower-level
TOTP/session/recovery events remain separate records. Role changes, invitations,
factor resets and lockouts register redacted intents in the same transaction for
the applicable before/after owner union. Provider dispatch and country detection
remain Stage 8a.8. Audit/intent failure rolls back the business change.

The admin OpenAPI and generated TypeScript/runtime response rules remain separate
from public artifacts. Runtime admin docs remain opt-in owner+step-up. The UI,
real HTTPS ingress, final security review, hosted verification and owner acceptance
are subsequent gates; no environment activation or phase sign-off is implied.
