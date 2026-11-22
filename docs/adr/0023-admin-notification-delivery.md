# ADR 0023: Admin notification delivery

Stage 8a.8 implements the notification contract in [ADR 0020](0020-admin-security-contracts.md).
The same PostgreSQL transaction records the security event and deduplicated delivery
intents. A lightweight Celery wakeup runs after the owning transaction commits.
Savepoints carry wakeups to their parent on release and discard them on rollback.
Celery Beat also runs a sweep every 30 seconds when delivery is enabled, so a lost
enqueue or worker restart leaves the database as the recovery source.

## Recipients and privacy

Invitation, role change, second-factor reset, temporary lockout and new-country
login alerts go to the deduplicated union of enrolled active owners at the event.
Before and after snapshots are taken for role changes and resets. At dispatch,
the worker rechecks the persisted recipient and their email. A demoted active
owner can still receive a redacted security notice from a past event. Disabled
accounts and unrelated pending accounts are suppressed. A pending owner can
receive the notice about their own factor reset. Publisher disable and removal
execution are reserved event names for Phase 8b.

The guarded API continues to return the one-use invitation token once. SES mode
also creates a separate delivery intent for the invitee. The outbox stores the
token as AES-GCM ciphertext bound to the invitation ID and `invite-delivery`
purpose, under a versioned keyring with no key material in common with the TOTP
keyring. Owner notices, audit records, task arguments and application logs carry
no invitation proof. The private email uses the configured admin origin and a URL
fragment for the future `/admin/invite` page. The browser sends the proof only when
the user explicitly submits enrolment. UI integration remains Stage 8a.9.

The worker rechecks invitation status, expiry, email and token hash before sending.
Acceptance, revocation and reissue cancel pending delivery and clear ciphertext.
Every terminal delivery outcome clears the ciphertext and key ID. An invitation
can be revoked after the worker's final read and before the provider accepts the
message. The emailed proof then fails the authoritative acceptance check. Console
mode records event and delivery ID only and uses the guarded API for private
invitation handoff. Disabled mode does not run the delivery sweep.

## Attempts and provider boundary

`FOR UPDATE SKIP LOCKED` claims one item at a time during dispatch. A lease lasts
60 seconds and fences completion. The worker checks remaining lease time before
provider I/O, releases SQL before sending, and caps attempts at five within 24
hours with exponential backoff. Stale leases are recoverable after worker death.
The stable delivery UUID is an SES tag. SES can accept the message and the worker
can crash before recording completion, so duplicates remain possible. A terminal
failure is retained for operator review. Retrying a private invitation after
terminal failure requires issuing a new invitation.

The production transport uses SES v2 via pinned Botocore. It uses only the EC2
instance-role credential provider, requires IMDSv2, disallows a proxy for instance
metadata, and targets the fixed regional SES endpoint with TLS. SDK retries are
disabled so the outbox owns the attempt budget. Production SES and IAM activation
remain environment checks. Tests inject an in-memory provider and make no AWS calls.

## Country transitions and storage

The factory loads a bounded local DB-IP Country Lite MMDB snapshot and verifies
the configured SHA-256 against the exact bytes used by the reader. Production
with admin credentials enabled requires a verified dataset. The existing admin
request guard supplies the socket peer or the overwritten dedicated header from
an explicitly trusted ingress. Private, shared, reserved, multicast and unknown
addresses do not change the baseline. The first known country sets the baseline.
A change between known countries records an audit event and owner intents inside
the successful login activation transaction. Country estimates do not control
authentication. There are no login-time geolocation requests.

Migration `c880001` follows `c860001` and adds private delivery fields, constraints
and a partial recovery index to the existing outbox. Downgrade drops private
delivery rows, preserves their underlying invitations and audit records, and maps
suppressed owner deliveries to the previous terminal failure state. Stop workers
and resolve pending deliveries before downgrading.
