# Stages 8a.1–8a.3 — Storage, credential primitives and audit intents

Date: 2026-11-17. Local implementation at the owner's explicit request, while
[earlier gates](phase-7-verification.md) remain open. [ADR 0020](adr/0020-admin-security-contracts.md)
and the [threat model](security/phase-8a-threat-model.md) remain the governing
contracts. No admin HTTP routes, sessions, bootstrap users, real email delivery
or development database rollout are introduced by this batch.

## Storage and migration

Migration **c810001 follows c650001**. It adds admin users, invitations, recovery
codes, purpose-bound challenges, the durable session registry, audit_log and
notification_intents. Constraints cover normalized unique identities, supported
roles/statuses, active-account factor presence, hash shapes, generations, expiry
and bounded delivery attempts. Models contain storage only and are exported from
models/__init__.py. Public news tables, vectors, indexes and contracts are retained.

The migration contains static reviewed PostgreSQL DDL; it does not import current
ORM models. Downgrade drops these identity/audit tables in reverse dependency
order. It cannot recover deleted identity, factor, recovery or audit values;
restore a reviewed backup if that history must survive. It does not remove global
database roles. The populated round-trip test preserves an existing news article.

`infra/postgres/provision-admin-runtime.sql` is an explicit operator step after
migrations, never a development startup hook. Run psql as schema owner/migrator
with `-v runtime_role=naijanews_runtime -f infra/postgres/provision-admin-runtime.sql`.
Review the target database first. It creates a NOLOGIN, non-superuser, non-owning
capability role, rejects privileged/owning/member role reuse, removes PUBLIC schema
CREATE and audit privileges, grants ordinary application DML and sequence usage,
then limits audit_log to INSERT/SELECT. It grants no audit UPDATE/DELETE/TRUNCATE
or schema ownership. Reapply/review grants after future migrations; broad default
privileges are deliberately not installed. Configure a separate reviewed runtime
login/secret through operator tooling; never give the application migration-owner
or superuser credentials. LOGIN activation is not part of this script.

The ACL test creates a uniquely named disposable LOGIN role, applies the actual
script, then connects using that role's own credentials. It proves permitted audit
inserts/reads and denied UPDATE/DELETE/TRUNCATE/ALTER. Reuse with an unexpected role
membership and database ownership are rejected: NOINHERIT alone would still permit
SET ROLE, while database ownership implies pg_database_owner powers. The guard
checks all ownership dependencies, not only application tables, and rejects
replication privileges. This is not
a test that mistakes a superuser connection for runtime privilege enforcement.

Development was previously observed at c410001 with a superuser role. No command
in this batch migrates that database or provisions its roles. A populated rollout
must first rehearse/back up c510001 and c650001, then c810001, with compatible old
readers/writers stopped. The Phase 5/6 recovery restrictions still apply. Admin
credential activation and restricted runtime credentials require separate rollout
review; the ordinary development Compose topology does not prove production safety.

## Credentials and configuration

Pinned runtime additions are argon2-cffi 25.1.0, argon2-cffi-bindings 26.2.0 and
cryptography 50.0.2, mirrored in requirements.txt and pyproject.toml. The resolved
native binding chain is pinned to cffi 2.1.1 and pycparser 3.12. These provide
the reviewed Argon2id and AES-GCM primitives; no custom encryption cipher exists.
TOTP uses the standard HMAC dynamic truncation with the RFC public known-answer
fixture and six digits, 30-second steps, ±1 counter acceptance.

Passwords retain exact text for hashing. Creation enforces 12–128 code points,
1024 UTF-8 bytes, offline screening and Argon2id m=19456 KiB/t=2/p=1. Verification
returns `(valid, needs_rehash)` so the later login service can upgrade only after
successful proof; unknown users pay a dummy hash cost. A two-slot nonblocking
process semaphore rejects excess hashing work through CredentialBusy. HTTP-level
quotas, lockouts and mapping that exception to a public problem belong to 8a.5–6.

The bundled [SecLists corpus and licence](../backend/app/security_data/README.md)
are pinned to an upstream commit with a checked raw SHA-256. Corrupt/missing data
cannot produce a new password hash. Screening is casefolded; stored hashes are not
trimmed, casefolded or normalized. This is a common/leaked-password list, not an
exhaustive breach database. Package-data configuration and Docker COPY include
the corpus/licence. No candidate password is sent to an external provider.

`ADMIN_CREDENTIALS_ENABLED=false` is the default. It gates keyring initialization,
not admin route exposure. When enabled, `ADMIN_CREDENTIAL_KEY_ID` selects a key in
the private JSON mapping `ADMIN_CREDENTIAL_KEYS`, whose values are strict base64
32-byte keys. Startup rejects malformed/missing key material without echoing it.
Tests inject synthetic keys; production must inject a reviewed SSM/IAM-provided
keyring before process startup. This batch does not provision SSM or introduce a
runtime AWS key fetch. Never prefix these settings with NEXT_PUBLIC or log them.

AES-GCM uses random 12-byte nonces, explicit key IDs and version/account/purpose
associated data. Ciphertext substitution, unknown/wrong keys and tampering fail
closed. Rotation keeps old decrypt keys, selects a new active encrypt key and
re-encrypts only through a future bounded audited owning maintenance operation;
the immutable Keyring already decrypts old versions. No silent key generation or
bulk live re-encryption occurs here.

The account service locks PostgreSQL account rows before TOTP/recovery consumption.
One monotonic counter spans future login/step-up flows. Recovery regeneration
returns ten random 128-bit codes once, stores only hashes, advances generation and
replaces prior hashes atomically, retaining at most ten rows per account. The
management advisory-lock key is 801001; later account-management writers must use
the same ordering before account locks. No caller should log or persist returned
plaintext recovery values beyond the intended one-time display.

Each credential operation has a clean-session owning facade and an explicit
`*_in_transaction` helper. The helpers flush without committing; later login and
recovery flows can combine challenge consumption, proof, registry writes and audit
in one owning transaction. The owning facades reject active caller transactions
without rolling them back. These internal primitives are not permission checks or
full authentication sessions; 8a.4–7 supply those boundaries before any route ships.

## Audit and notification intent semantics

`services.audit.record` requires an owning transaction and never commits. It
allowlists action names and bounded before/after state values, rejects secret or
arbitrary text fields, supports unknown principals without creating users and
requires identical content when an event ID is retried. Caller-supplied context
must be trusted server metadata, not copied raw from secret-bearing request bodies
or headers. Session handles must be independent UUID handles, not cookie bearer
IDs; principal correlation is hashed. User agents are stored as bounded one-way
correlations, preserving privacy even if an attacker embeds credentials there.

State transition and success audit commit or roll back together. The tests inject
failure after proof consumption and audit flush, proving neither survives rollback.
Unknown/failed proof events use a separate owning operation where appropriate;
there is no success event for an aborted mutation. This batch defines login,
step-up, lockout and session action names but does not claim those later flows
are already implemented. SQL audit ACLs protect runtime history, not a malicious
database owner/migrator or compromised host.

`register_intent` creates a redacted owner-alert intent within the audit transaction,
with unique `(event_id, recipient_id)` delivery identity. It has no email or broker
side effect. Committed SQL is the recoverable source of truth: a later worker can
call `claim_pending` even when enqueue never happened. Claiming is bounded to 100
rows and uses SKIP LOCKED, a 60-second lease and a unique fencing token. Each claim
consumes one of five attempts, including a crash. Expired leases recover; stale
workers cannot mark later attempts sent. Failed attempts back off from five seconds
to a one-hour cap, and age >=24h or attempts exhausted becomes failed when swept.
Sent intents are not claimed again. No exactly-once provider delivery is promised.

Current alert registration supports invite creation, role change, factor reset
and lockout. Private invitation-link payloads, country-change selection, recipient
resolution, actual task scheduling and console/SES adapters remain 8a.7–8a.8.
No audit row is updated to record delivery status. Provider integration must not
undo committed security changes on email failure.

## Verification

Full mandatory run: **1,143 tests pass**, zero failures/skips/xfails, with 68
inherited Flask-Migrate get_engine deprecation warnings. Existing Phase 3 quality
and cross-process refresh proofs and Phase 4/5/6 requirement ledgers pass. This is
local verification, not a hosted CI run.

Final focused run: **22 tests pass**, with six inherited migration warnings.
It exercises real populated upgrade/downgrade/upgrade, constraints, password bounds/
screening/rehash/capacity, AES tamper/context/rotation, TOTP known answers and all
three offset races on independent database connections, recovery invalidation,
audit rollback, unknown-user rejection, committed-only intents, lost-enqueue/lease
recovery and runtime-role ACLs. The full run includes unsafe-role-membership
rejection and bounded recovery rows. The final focused run additionally verifies
the last ownership/replication provisioning hardening, including a disposable
database-owner rejection. That final SQL/test-only change follows the full run;
no application behavior changed after it.

Static checks pass: Ruff, formatting, strict mypy on 110 app files, six import
contracts and Bandit. Host type checking initially lacked the new dependencies;
the authoritative mypy run uses the rebuilt Python 3.12 test image. Initial runtime
testing exposed a config/core initialization cycle; deferring the runtime Keyring
import resolved it. The failed trial is retained with the final evidence.

The public OpenAPI response equals the committed contract. Default factory
configuration has no credential keyring and exposes no admin routes. No public
schema or frontend artifact change is needed.

The reproducible Linux probe in `infra/scripts/benchmark-admin-credentials.py`
records 20 samples after three warmups for known/unknown principals at concurrency
one/two. Its four p95 values are 71.25/57.31/48.54/91.96 ms; added peak RSS is
38.13 MiB (total peak 116.51 MiB), on four reported CPUs under Docker/WSL2. Both
ADR budgets pass (<=1s and <=128 MiB added RSS). The full suite was stopped before
measurement. These small local samples do not certify production capacity or
constant-time HTTP behavior; later quotas and real HTTPS authentication are separate.

The declared runtime/development requirements audit passes with no known
vulnerabilities, including resolved transitive packages. The installed-package
audit finds no advisories in application/credential packages,
but returns nonzero for inherited base-image pip 25.0.1 (12 advisory records, six
unique IDs). Raw findings are retained; no advisory is suppressed. Image/build-tool
maintenance remains open. This batch does not claim an entirely clean image audit.
The pinned offline Gitleaks directory scan of current changed/new source files
passes. Dependency resolver TLS needed the trusted CA configured in both Requests
and pip; verification remained enabled.

Full mandatory acceptance, contract equality, dependency audit and measured Argon2
budgets are recorded in [batch evidence](evidence/phase8a/stages8a.1-8a.3/verification.json).
Use actual outcomes there; the historical Phase 7 green subsets do not certify this
batch. Hosted CI, manual/independent security review, actual SSM/SES/HTTPS activation
and owner phase acceptance remain pending. The default credential gate stays off.

Reproduction from the repository root, sequentially:

```powershell
docker build --target dev -t naijanews-backend:dev backend
./infra/scripts/test-backend.ps1 -PytestArgs @('tests/unit/core/test_credentials.py', 'tests/integration/test_admin_foundation.py', '--tb=short')
./infra/scripts/test-backend.ps1 -PytestArgs @('--require-integration', '--phase3-evidence-dir=test-results/phase8a-full', '--junitxml=test-results/phase8a-full/full.xml', '-o', 'junit_family=xunit1')
```

Bash uses `bash ./infra/scripts/test-backend.sh` with the same pytest arguments.
The test image now includes psql for the real provisioning-script test; production
images do not add that client. The test Compose mounts infrastructure SQL read-only,
uses generated credentials and disposable data, then removes only its own project.
Do not merge it with development Compose. Never point truncating fixtures at live
data. Test output is excluded from Docker build context to avoid uploading large
historical acceptance artifacts into application images.

To repeat the capacity probe, mount this repository's `infra/scripts` read-only at
`/verification` in `naijanews-backend:dev`, with `--network none`, and run
`python /verification/benchmark-admin-credentials.py`. Run it after heavy suites.
Use `ruff check app tests *.py`, `ruff format --check app tests *.py`,
`python -m mypy app`, `lint-imports` and `bandit -r app -q` inside backend/.
Explicit source paths keep ignored, temporary evidence helpers out of linting in
a bind-mounted test image; a fresh CI checkout uses its existing `ruff check .`.
