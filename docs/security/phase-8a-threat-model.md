# Phase 8a threat model and acceptance map

Date: 2026-11-16. Design baseline only. Implementation and security review pending.
Normative contracts: [ADR 0020](../adr/0020-admin-security-contracts.md).

## Assets, actors and boundaries

Protect admin authority, credentials/factors/recovery material, session payloads,
owner continuity, immutable audit, notification delivery and existing public news.
Threat actors include anonymous attackers, a malicious/compromised viewer/editor,
a stolen session holder, a malicious invite recipient, a misconfigured proxy and
concurrent/crashed processes. Operators/migrators and SSM key administrators are
privileged trust boundaries; runtime audit ACLs do not defend against a database
superuser or compromised host. Document these limits rather than claiming otherwise.

Boundaries: browser ↔ TLS nginx ↔ Flask/Next; Flask ↔ PostgreSQL; Flask/worker ↔
Redis; config ↔ SSM; delivery worker ↔ SES. Browser role displays, forwarded headers,
tokens and provider responses are untrusted inputs. Next never owns authorization.
Development HTTP topology and the Phase 7 HTTP lab do not certify admin TLS.

## Required adversarial cases

| Threat | Required countermeasure and negative proof | Acceptance IDs / stage |
|---|---|---|
| Password-only or invitation becomes admin | Purpose-bound restricted states; direct protected calls before TOTP deny | P8A-01, 10, 11 / 8a.5–7 |
| Login CSRF/session fixation | Pre-auth synchronizer token + exact Origin; rotate cookie/CSRF after auth; foreign/missing token has no side effect | P8A-06, 08 / 8a.4–6 |
| Brute force/account enumeration | Same-cost dummy verification, uniform errors/shadow counters, distributed limits and durable atomic lockout; timing distribution review | P8A-03, 09 / 8a.2, 5–6 |
| Argon2 memory/CPU exhaustion | Bounds before hashing, distributed admission plus two-worker local cap; recorded latency/RSS at concurrent load | P8A-03, 18 / 8a.2, 12 |
| TOTP replay or clock abuse | One durable monotonic consumed counter across login/SU; race all three accepted time offsets in separate processes | P8A-04 / 8a.2, 6, 11 |
| Recovery/invite replay | Hash-only atomic consume; wrong purpose/account/generation/expiry denies; simultaneous redemption has one winner | P8A-05, 11 / 8a.2, 7 |
| Recovery disables mandatory MFA | Recovery grants enrolment-only scope, never normal session; sole-owner reset preserves a usable owner | P8A-05, 10, 12 / 8a.6–7 |
| Viewer/editor escalation or mass assignment | Factory metadata validation, exact role matrix, safe PATCH allowlist and target ownership; no wildcard owner bypass | P8A-07, 12 / 8a.5–7 |
| Stolen cookie performs owner action | Fresh session/generation-bound SU, replay denied; exactly-five-minute boundary denies | P8A-04, 07, 10 / 8a.6–7 |
| Revoked session resurrected by Redis touch/reset | Durable registry/generation invalidation plus atomic Redis touch; fail closed, multi-process races and outage tests | P8A-06, 12 / 8a.4, 11 |
| In-flight authorization outlives role change | Revalidate actor/session under ordered SQL locks for sensitive commits; test both lock orders | P8A-06, 12 / 8a.7, 11 |
| Concurrent last-owner removal | Shared management lock and usable-owner invariant, including CLI/factor resets; dual demotion/deactivation races | P8A-12 / 8a.7, 11 |
| Audit rewritten or detached from mutation | Restricted non-owner runtime DB grants; same-transaction audit; rollback/failure tests and denied UPDATE/DELETE/TRUNCATE | P8A-02, 13 / 8a.1, 3 |
| SQL/Redis crash yields unaudited authority | Pending→Redis→active registry protocol; crash injection after every boundary; no successful cookie until durable success audit | P8A-06, 13 / 8a.3–6, 11 |
| Secrets in logs/cache/browser storage | Safe session handles, token-route redaction, bounded audit allowlist, no-store/no-referrer; inspect proxy/app/provider/trace artifacts | P8A-13, 16 / 8a.3, 8–11 |
| Ciphertext substitution/key loss | AES-GCM account/purpose binding, unique nonces, keyring validation; tamper/wrong-account/rotation/backup tests | P8A-03 / 8a.2 |
| Cross-site framing or script injection | Nonce CSP, frame denial, escaped text, JSON validation and no admin CORS; production-browser violations fail | P8A-08, 16 / 8a.5, 9–11 |
| Forged client country or quota identity | Socket peer default; only verified ingress may supply overwritten dedicated header; spoof/multiple-hop/private-IP tests | P8A-08, 09, 14 / 8a.5, 8, 11 |
| Lost/duplicate or rollback email | Transactional intents, bounded retry/recovery, stable event ID, explicit duplicate semantics; fake-provider crash/rollback tests | P8A-14 / 8a.3, 8 |
| Admin API/spec leaks through public transport | Separated specs/components/runtime rules, no-store on errors/HEAD, public generation diff and no admin cookie forwarding | P8A-15, 16 / 8a.5, 9, 12 |
| TLS/proxy bypass | Real trusted test HTTPS, cookie-attribute checks, no direct app/data ports and retained internal-path denial | P8A-16 / 8a.11 |
| Missing tests declared accepted | Exact method/role/state registries reject absent/skipped/xfail cases; raw evidence and reviewer/pending ledger | P8A-17–19 / 8a.12–13 |

## Review procedure and remaining decisions

Each implementation stage attaches positive and negative cases, raw outcomes and
its revision/source hashes. Use synthetic credentials and intercepted providers;
never run truncating fixtures against development. Add PostgreSQL/Redis races to
the inherited mandatory acceptance gate; run heavy suites serially. Manual review
covers timing/enumeration, password managers/paste, recovery usability, keyboard,
screen readers, zoom and operational compromise response. ASVS 5.0.0 is the pinned
review reference; exact IDs and reviewer decisions are an 8a.12 deliverable.

Residual risks include account-lockout denial of service, allowed in-flight reads,
provider duplicate email, malicious host/migrator access and dependence on trusted
clock/key backups. Local test results cannot verify actual IAM/SSM/SES, production
TLS or owner identity. Dataset/dependency selection gates are listed in ADR 0020.
Phase 7 failures and hosted/owner approval remain open in the baseline report.
