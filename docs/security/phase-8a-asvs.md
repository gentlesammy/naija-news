# Phase 8a ASVS 5.0.0 authentication and session review

Codex performed the local repository and evidence review on 2026-11-23.
Independent reviewer assignment and disposition are pending. The scope covers
Level 1 and Level 2 controls in the pinned V6 and V7 chapters for the
admin account paths. The local threat model also covers request boundaries,
audit, outbox and resource risks. These statuses describe the reviewed
implementation and evidence only. [OWASP ASVS 5.0.0 V6](https://raw.githubusercontent.com/OWASP/ASVS/v5.0.0/5.0/en/0x15-V6-Authentication.md)
[OWASP ASVS 5.0.0 V7](https://raw.githubusercontent.com/OWASP/ASVS/v5.0.0/5.0/en/0x16-V7-Session-Management.md)
[Threat model](phase-8a-threat-model.md)

## Authentication

| Control | Disposition and evidence |
| --- | --- |
| 6.1.1 | Documented Redis per-peer/identity quotas and durable lockout. Anti-automation tests exercise expiry and failure. An independent reviewer still needs to assess malicious lockout risk for the planned exposed profile. [Guards](../phase-8a-stages-8a.4-8a.5.md) |
| 6.1.2 | Open. The offline denylist has provenance and integrity checks. A NaijaNews-specific organization/product vocabulary has no separate review or evidence. |
| 6.1.3 | Password/TOTP, enrolment, recovery, and operator pathways are enumerated with authority and expiry. [Handoff](../phase-8a-handoff.md) |
| 6.2.1 | Locally verified 12-character minimum for new passwords. The longer recommendation remains an owner policy consideration. [Credential evidence](../phase-8a-stages-8a.1-8a.3.md) |
| 6.2.2, 6.2.3 | Local browser and HTTP evidence covers current and replacement passwords, fresh TOTP, and revocation. [HTTPS evidence](../phase-8a-stage-8a.11.md) |
| 6.2.4 | Partial. Offline common-password screening is implemented and integrity-checked. A reviewer must verify coverage of the most frequent policy-eligible passwords against the exact pinned corpus and record the result. [Corpus evidence](../phase-8a-stages-8a.1-8a.3.md) |
| 6.2.5 | Locally verified direct text acceptance, without required character classes. [Credential evidence](../phase-8a-stages-8a.1-8a.3.md) |
| 6.2.6 | Local UI review and production browser tests cover masked password controls. [Browser evidence](../phase-8a-verification.md) |
| 6.2.7 | Partially verified. Browser forms expose password-manager metadata and accept paste. Native and third-party password-manager review remains pending. [Browser evidence](../phase-8a-stages-8a.9-8a.10.md) |
| 6.2.8 | Credential tests cover exact password text and bounded invalid input. [Credential evidence](../phase-8a-stages-8a.1-8a.3.md) |
| 6.2.9 | Application uses a 128-character ceiling with a separate byte bound. Reviewed the credential implementation and form constraints. [Credential evidence](../phase-8a-stages-8a.1-8a.3.md) |
| 6.2.10 | Verified by design inspection. Login, explicit replacement, and parameter rehash preserve password validity across time. |
| 6.2.11 | Open with 6.1.2. Product-specific denylist coverage requires a documented review and evidence. |
| 6.2.12 | Partial. The password corpus screens common passwords offline. Breach-list coverage and refresh cadence require a separate provenance decision. [Credential evidence](../phase-8a-stages-8a.1-8a.3.md) |
| 6.3.1 | Local evidence covers scoped quotas, five-failure durable lockout, and generic credential errors. [Verification](../phase-8a-verification.md) |
| 6.3.2 | Local bootstrap tests start with no usable accounts and verify one first-owner reservation. [Lifecycle evidence](../phase-8a-stages-8a.6-8a.7.md) |
| 6.3.3, 6.3.4 | Local HTTP and browser evidence rejects authority after password alone and after incomplete or recovered enrolment. Operator bootstrap is documented. [HTTPS evidence](../phase-8a-stage-8a.11.md) |
| 6.4.1, 6.4.2 | Random, single-use setup and invite proofs expire. The user supplies the lasting password and the routes expose no hint or knowledge-question flow. [Lifecycle evidence](../phase-8a-stages-8a.6-8a.7.md) |
| 6.4.3 | Open. The repository provides factor recovery with the existing password. Forgotten-password recovery requires an approved procedure that preserves MFA. [Handoff](../phase-8a-handoff.md) |
| 6.4.4 | Application recovery tests cover password plus an unused recovery code or owner/operator verification and new TOTP setup. Human identity proof and equivalent enrolment controls require an operational review. [Handoff](../phase-8a-handoff.md) |
| 6.5.1 | Passed local control tests for counter replay, recovery consumption and concurrent proof exchanges against independent Flask processes. [HTTPS evidence](../phase-8a-stage-8a.11.md) |
| 6.5.2 | Local tests cover hash-only recovery lookup. Recovery values have 128 bits of entropy, and TOTP factors use account-bound authenticated encryption. [Credential evidence](../phase-8a-stages-8a.1-8a.3.md) |
| 6.5.3, 6.5.4 | Standard-library random generators supply proof and seed material. Tests cover recovery entropy, seed binding and known TOTP answers. [Credential evidence](../phase-8a-stages-8a.1-8a.3.md) |
| 6.5.5 | Open interpretation. Each TOTP step is 30 seconds and the verifier accepts the adjacent steps for skew. The reviewer must assess the effective acceptance window. Invitation lifetime is 24 hours as an enrolment proof and needs a scope decision if treated as out-of-band authentication. |
| 6.6.1 | Out of scope. The application uses a time-based authenticator and recovery codes. |
| 6.6.2, 6.6.3 | No out-of-band sign-in factor is implemented. Invitation and setup proofs remain covered by restricted context, one-use and rate-limit tests. Confirm their scope and lifetime with the independent reviewer. |
| 6.8.1–6.8.4 | Out of scope. Phase 8a uses local identities. |

## Sessions

| Control | Disposition and evidence |
| --- | --- |
| 7.1.1 | Idle and absolute limits are documented, with clock-controlled and browser evidence. The independent reviewer confirms their risk and NIST rationale. [Contracts](../adr/0021-bounded-admin-sessions-and-request-guards.md) |
| 7.1.2 | The 20-session account cap is documented and enforced under the session reservation lock. [Contracts](../adr/0021-bounded-admin-sessions-and-request-guards.md) |
| 7.1.3 | Out of scope for local accounts. Federated session coordination would need a separate review. |
| 7.2.1–7.2.3 | Flask verifies 256-bit, dynamically generated opaque references against both Redis and PostgreSQL. Live tests cover failure closure and cross-process authority. [HTTPS evidence](../phase-8a-stage-8a.11.md) |
| 7.2.4 | Partial. Initial authentication issues a new bearer. Successful step-up updates the same session row, so rotation on step-up needs a design decision. |
| 7.3.1, 7.3.2 | Local clock-controlled expiry and HTTPS idle proof cover the documented 30-minute idle, eight-hour absolute limits. [Verification](../phase-8a-verification.md) |
| 7.4.1 | Durable revocation, expiry, logout idempotence and no stale authority across independent processes passed locally. [HTTPS evidence](../phase-8a-stage-8a.11.md) |
| 7.4.2, 7.4.3 | Deactivation and credential changes revoke the current generation transactionally. Local race and owner tests cover reauthentication and the last-owner guard. [Verification](../phase-8a-verification.md) |
| 7.4.4 | The protected browser layout exposes sign-out. [Browser evidence](../phase-8a-verification.md) |
| 7.4.5 | Partial. Owners can terminate a selected session after step-up. Account deactivation and credential changes revoke the affected account's sessions. Application-wide termination requires an approved operational procedure and proof. [Handoff](../phase-8a-handoff.md) |
| 7.5.1 | Partial. Password change verifies both current password and fresh TOTP. Other sensitive owner actions use the session plus recent TOTP. The independent reviewer must assess whether that meets full reauthentication for each operation. |
| 7.5.2 | Open. Users can view and revoke their own sessions, but self-revocation currently uses session authority and CSRF without another factor challenge. |
| 7.6.1, 7.6.2 | Out of scope. The application has no federated authentication or relying-party integration. |

## Threat-model dispositions

- Replay, privilege changes, last-owner races, CSRF, exact origin and trusted peer
  policy have integration and real ingress evidence. The authorization test
  independently inventories Flask routes and exercises real session states.
- Audit coverage now includes password and enrolment challenge creation and
  cancellation. Runtime PostgreSQL access tests cover append-only privileges.
  Transaction rollback and provider recovery evidence preserve the distinction
  between an account change, derived revocations, and notification delivery.
- Resource bounds and visible/browser accessibility have automated local
  evidence. Independent abuse evaluation, sustained production capacity,
  manual screen reader review, and environment-level compromise drills are
  open. See the [acceptance ledger](../phase-8a-verification.md).
