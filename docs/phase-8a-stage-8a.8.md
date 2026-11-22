# Stage 8a.8 — Security notifications

The admin outbox can deliver owner alerts for invitations, role changes, factor
resets, temporary lockouts and successful logins from a different known country.
SES can send a separate private email to the invitee. The console provider emits
redacted event summaries. See [the delivery contract](adr/0023-admin-notification-delivery.md).

## Local operation

Apply `c880001` after `c860001` before running the updated admin code. Existing
owner outbox rows are preserved. Disable Beat and drain the sender before a
downgrade. The operator may reapply the existing runtime-role script if runtime
grants need repair. This migration adds fields to an existing granted table.

The default `ADMIN_NOTIFICATION_PROVIDER=disabled` leaves dispatch off. In
development, set `ADMIN_NOTIFICATION_PROVIDER=console` in the intended environment
and start the worker and Beat. The acknowledgement records successful console
handling, so later enabling SES does not replay those notices. Queue `celery`
handles both the post-commit wakeup and the periodic recovery task. The application
keeps the existing private manual invitation handoff in this mode.

In production, configure `ADMIN_NOTIFICATION_PROVIDER=ses`,
`ADMIN_NOTIFICATION_SES_REGION`, `ADMIN_NOTIFICATION_FROM`, the distinct
`ADMIN_INVITE_DELIVERY_KEY_ID` and JSON `ADMIN_INVITE_DELIVERY_KEYS` keyring, and
the existing admin credential/origin settings. Provide a verified SES sender,
EC2 instance profile with narrowly scoped `ses:SendEmail`, and direct IMDSv2
access. Restrict the role to the sender identity and verify recipient delivery in
the intended SES region. [SES v2 SendEmail](https://docs.aws.amazon.com/ses/latest/APIReference-V2/API_SendEmail.html)
and [SES IAM permissions](https://docs.aws.amazon.com/ses/latest/dg/control-user-access.html)
describe these controls. Exclude `169.254.169.254` from outbound proxies. Use only the EC2 role and
keep the keys in the reviewed secret injection flow. Preserve prior decrypt keys
until their pending private deliveries reach a terminal state. Enable SES only
once the intended enrolment client is available and the environment delivery
checks pass. No AWS activation or test email is part of this stage.

## Country dataset maintenance

Use the [DB-IP Country Lite MMDB](https://db-ip.com/db/download/ip-to-country-lite)
release from the publisher. [DB-IP](https://db-ip.com) provides the data under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The country alert text
includes attribution. Retain it on any later page displaying these estimates.
The data is supplied separately from the application and stays out of Git and
container images. The verified release for local compatibility is November 2026.
The publisher lists checksums for the **decompressed** MMDB.

The operator reviews monthly releases, verifies the publisher checksum, computes
SHA-256 on the decompressed file, mounts it read-only, and sets
`ADMIN_COUNTRY_DATABASE` to the absolute path inside the service and
`ADMIN_COUNTRY_SHA256` to the lowercase digest. Stage a new file and digest
together, restart the processes to load the snapshot, verify startup and retain the
prior reviewed pair for rollback. The factory rejects missing, mismatched or
invalid production data when admin credentials are enabled. Synthetic tests
inject the mapping; there is no online lookup or download during login.

## Recovery and diagnostics

Inspect counts by outbox state, oldest due time and attempts, plus the redacted
stable delivery ID in logs. No delivery details require dumping the ciphertext,
message body or credentials. Beat resubmits the sweep after a lost wakeup. An
expired lease makes the intent claimable again. A provider acknowledgement may
precede a crash, so a redelivery with the same delivery ID can create a duplicate
mail. Repair the provider before reissuing an undelivered private invitation.
If delivery is disabled after running SES, cancel or drain pending private items
before retiring their keyring. When enabled again, the sweep rejects expired,
accepted and revoked invitations and clears their encrypted delivery data.

## Verification

The full mandatory backend run passed **1,353 tests** with zero failures or
skips, including **726 integration cases**. It ran in 19m 13s and emitted 78
warnings from the existing Flask-Migrate `get_engine()` deprecation. The runner
produced the retained Phase 3–6 acceptance artifacts and removed its disposable
PostgreSQL, Redis and network resources. See the
[verification manifest](evidence/phase8a/stage8a.8/verification.json) for source
hashes, output logs and JUnit results.

Local tests use fake providers, synthetic admin accounts and disposable PostgreSQL
and Redis. The first focused run passed 47 unit and 95 integration cases. It also
identified lint issues in the initial change, now corrected. Final Ruff lint and
format checks, strict mypy on 125 application files, six import contracts, Bandit,
`pip check`, 47 focused unit cases and 14 notification integration cases pass.
The registry audit of pinned runtime requirements reports no known vulnerabilities.
The first audit attempt could not write its cache. A rerun with a private container
cache succeeded. The pinned Gitleaks scan of changed files found no secrets.

The November 2026 dataset passed its published checksum and the application
reader loaded it with networking disabled. IPv4 and IPv6 returned country data,
and the private address check returned unknown. The first IPv6 spot check assumed
a country the dataset did not return. The successful smoke used a different IPv6
address and checked this release independently of deterministic synthetic tests.

To reproduce the full backend run in a separate image and disposable stack:

```powershell
docker build --target dev -t naijanews-backend:8a8-test backend
$env:BACKEND_TEST_IMAGE = 'naijanews-backend:8a8-test'
./infra/scripts/test-backend.ps1 -PytestArgs @('--require-integration', '--phase3-evidence-dir=test-results/phase8a88-gates', '--junitxml=test-results/phase8a88-full.xml', '-o', 'junit_family=xunit1')
```

Real ingress trust, browser enrolment, live SES/IAM capability, independent
security review, hosted CI and owner sign-off remain pending. Development data
and services have not been migrated or restarted by this stage.
