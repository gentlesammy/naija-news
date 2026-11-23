# Phase 8a operator handoff

Use the [acceptance ledger](phase-8a-verification.md) for release status and
the [ASVS review](security/phase-8a-asvs.md) for open security findings.
This handoff covers the admin account foundation through migration `c880001`.

## Release prerequisites

1. Record the deployed revision, backup identifier, migration head, and rollback
   image. Keep a recoverable encrypted database backup and verify restore under
   the migration identity in a separate environment before the populated rollout.
2. Review and run `flask --app wsgi db upgrade` with the migration identity.
   The sequence is `c650001 → c810001 → c860001 → c880001`. Apply the
   [runtime grant script](../infra/postgres/provision-admin-runtime.sql) as the
   schema owner with `psql -v runtime_role=naijanews_runtime -f <reviewed-script>`.
   Provision the runtime login credential separately through the deployment's
   secret mechanism. The API and workers use the non-owning runtime role with
   audit `SELECT` and `INSERT` only. Verify `UPDATE`, `DELETE`, and
   `TRUNCATE` denial and inspect the migration head before starting readers.
3. Put nginx in front of Next.js and Flask on one HTTPS origin. Set
   `ADMIN_ORIGIN` to that exact origin, including any nonstandard port. Keep app
   and data listeners private. Deny the internal frontend receiver at public
   ingress. Where the reviewed deployment supplies a trusted ingress peer,
   configure the exact peer in `ADMIN_TRUSTED_INGRESS_PEERS` through the Flask
   configuration and have that ingress replace `X-Admin-Client-IP` with its
   observed client address. The field is a code/config override, so verify the
   deployment wiring before assuming it applies. Check forged headers and
   upstream app reachability on the actual ingress.
4. Keep `ADMIN_DOCS_ENABLED=false` by default. Run the same-origin CSRF probe,
   anonymous authorization and privacy checks, public CORS and internal denial,
   and a synthetic browser account journey in the intended environment. Use
   the [isolated lab](phase-8a-stage-8a.11.md) for the matching local commands.
   The Windows runner accepts the pinned Linux Chromium client when host
   loopback TLS resets.

## Configuration and ownership

| Setting | Operator action |
| --- | --- |
| `DATABASE_URL`, `REDIS_URL`, Celery broker/result URLs | Inject the approved runtime login and isolated application stores. Keep migration credentials with the operator. |
| `SECRET_KEY` | Inject the environment signing secret. Coordinate replacement with session, CSRF and cursor recovery checks. |
| `ADMIN_ORIGIN` | Supply the approved canonical HTTPS origin, for example `https://news.example.test`. An empty setting fails admin origin checks closed. |
| `ADMIN_CREDENTIALS_ENABLED`, `ADMIN_CREDENTIAL_KEY_ID`, `ADMIN_CREDENTIAL_KEYS` | Enable only after database and ingress verification. The keyring is a JSON object from key ID to base64 of 32 random bytes. Publish the active ID and the entire required decrypting keyring together. |
| `ADMIN_COUNTRY_DATABASE`, `ADMIN_COUNTRY_SHA256` | Mount the checksum-pinned DB-IP Country Lite MMDB at an absolute path. Production credentials require the reviewed dataset. Retain licence/attribution and record the monthly file's provenance and lowercase SHA-256 before coordinated deployment. |
| `ADMIN_NOTIFICATION_PROVIDER` | Keep `disabled` until the owner approves D21 and verifies the environment. `console` is development-only and records redacted summaries. |
| `ADMIN_NOTIFICATION_SES_REGION`, `ADMIN_NOTIFICATION_FROM` | Set the approved region and verified sender for the production `ses` provider. |
| `ADMIN_INVITE_DELIVERY_KEY_ID`, `ADMIN_INVITE_DELIVERY_KEYS` | Supply a separately generated 32-byte keyring dedicated to encrypted invitation delivery. |

Use the reviewed dependency pins and image digests from the deployment
manifest. Review audit findings before updating pins and re-run the local
gates on changed images. The credential denylist is an offline packaged
artifact with a pinned digest, and the country dataset has a separate
operator-managed release and checksum. Ownership of application keys, the
password corpus provenance and the country update schedule belongs in the
release record. [Credential and storage evidence](phase-8a-stages-8a.1-8a.3.md)
[Country and mail details](phase-8a-stage-8a.8.md)

Load production secrets from approved Systems Manager `SecureString`
parameters. Restrict parameter reads to the named deployment paths and scope
KMS decrypt to the corresponding keys. Inject secrets through the deployment
mechanism, keeping values out of command arguments, source, shell capture, and
application logs. The repository reads injected settings. SSM provisioning and
IAM belong to the environment operator. [AWS Parameter Store setup](https://docs.aws.amazon.com/systems-manager/latest/userguide/parameter-store-setting-up.html)

Use an EC2 instance profile with IMDSv2, the minimum SES send permissions and
the approved sender identity. Test the production worker's credential
resolution, verified sender, per-region SES sandbox or production access, and
one reviewed delivery through the fixed SES region before enabling real mail.
The application adapter uses the EC2 role and one recipient per send. Production
verification remains an operator action. [AWS IMDSv2](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/configuring-instance-metadata-service.html)
[SES production access](https://docs.aws.amazon.com/ses/latest/dg/request-production-access.html)

## Bootstrap and recovery

1. The authorized operator runs
   `flask --app wsgi admin create <first-owner-email> --role owner` in a private
   terminal. Click prompts for the password and confirmation with echo hidden.
   The CLI outputs a single-use setup code valid for 10 minutes. The owner enters
   the code and password at `/admin/enrolment`, confirms the new TOTP factor, and
   stores the ten recovery codes offline. Login then requires password and a
   fresh TOTP code.
2. The first owner uses `/admin/invites` with fresh TOTP step-up to invite the
   named second owner. Confirm the identity and role out of band. The recipient
   uses the one-use invitation within 24 hours, chooses a password, confirms
   TOTP, and signs in independently. Confirm both named owners can authenticate
   and securely store recovery codes before launch. Reissue revokes outstanding
   unused proof for the same address and cancels pending setup.
3. A user with the password and an unused recovery code uses `/admin/recovery`
   to stage a replacement factor. Consumption revokes existing sessions.
   Confirmation activates the replacement and issues ten fresh codes. Old
   codes become invalid. The restricted setup context permits enrolment only.
4. An owner with fresh step-up can reset another eligible account in
   `/admin/users`. The routine operator alternative is
   `flask --app wsgi admin reset-2fa <email>`. Deliver the 10-minute setup code
   privately after verifying the recipient. The user needs the existing
   password and must confirm a new TOTP before login. The operation preserves at
   least one usable owner.
5. For a sole owner, use the separately authorized emergency process after
   identity verification. The operator runs
   `flask --app wsgi admin reset-2fa <email> --emergency` and confirms a new
   TOTP in the private terminal. The previous factor, sessions and recovery
   codes are replaced or invalidated atomically. The owner reauthenticates
   and regenerates recovery codes after step-up. The CLI does not replace a
   forgotten password. Escalate a forgotten password or lost proof custody to
   the named release/security owner for an approved recovery decision.
   Keep attendance and approval records outside the application audit log.

## Authority and incident response

- The [admin OpenAPI contract](openapi/v1-admin.json) describes method and
  permission requirements. Viewer and editor hold only account self-service
  permissions during 8a. Owner permission plus TOTP within five minutes gates
  owner actions. Flask checks the exact Origin and the current session or
  restricted pre-auth CSRF token for every mutation. Tokens remain in memory.
  The `__Host-session` and `__Host-admin-preauth` cookies are Secure,
  HttpOnly, SameSite=Strict and root-path.
- Each account is capped at 20 sessions. The runtime rejects a new
  reservation at the limit. Sessions have a 30-minute idle limit and
  eight-hour absolute limit. Use `/admin/sessions` for self-service revocation
  or the owner session controls under `/admin/users`. Password, role, and
  factor changes invalidate affected sessions. Review audit actions such as
  `session.revoked`, `sessions.revoked`, and `account.disabled` by event ID.
- If Redis is unavailable, honor 503 and Retry-After. Restore the intended
  Redis and worker connectivity. Redis data loss invalidates sessions that
  lack cached authority. SQL generations and registry revocations still
  prevent resurrecting older sessions. Reauthenticate through the normal
  password/TOTP flow.
- If PostgreSQL or audit writes fail, repair SQL availability and the runtime
  audit INSERT permission. Retry after checking committed state. The owning
  transactions roll back the related account mutation when audit fails.
  Failed logout can leave the cookie while durable authority is unavailable.
  Check the registry and revoke once the services recover.
- For TOTP rejection, verify UTC/NTP on API hosts and the authenticator device.
  Use the next fresh code and honor lockout and Retry-After. Password and
  factor verification share documented Redis/SQL controls. Five failures set
  a durable 15-minute lockout. See the
  [request guard contract](adr/0021-bounded-admin-sessions-and-request-guards.md).
- For notification trouble, inspect queued, leased, sent, suppressed and failed
  intent state and attempts by safe event/delivery ID. Check worker, beat,
  region, account access and provider health. Committed intents survive lost
  enqueue and are recovered by beat. Inspect terminal failure and current
  recipient eligibility before issuing a fresh invitation. Keep provider
  bodies, proofs, headers, DSNs, cookies and keys out of diagnostic capture.
- For credential-key rotation, deploy decrypt access to old IDs and make the
  new ID active together. Existing encrypted factors and any encrypted pending
  objects need their original keys until rotation, re-enrolment or expiry.
  Inventory referenced key IDs before retirement and keep protected backups
  under separate access. Treat a lost or compromised credential key as an
  incident. Restrict ingress and arrange audited revocation and replacement
  with the named owners. A mail key rotation also needs outstanding private
  intents to resolve before removing their old key.

## Rollback and handover

For application rollback, stop the updated workers/readers, select the reviewed
compatible image/schema pair, and verify dependencies, runtime grants, and
ingress controls before restoring traffic. Review migration compatibility
explicitly before moving the schema head. Dropping admin migrations can remove
credentials, audit history, pending factors or private intent state. Use the
approved encrypted backup/restore procedure for destructive recovery and
re-verify access, revocation and key availability after restoration.

| Gate | Responsible party and action |
| --- | --- |
| Implementation and local evidence | See the [acceptance ledger](phase-8a-verification.md) for test, audit and inherited outcomes. |
| D14 / D22 | Project owner names at least two launch owners, records roles and confirms both accounts and proof custody. |
| D20 / D21 | Project owner and deployment operator confirm network exposure and delivery settings, then verify actual ingress, SSM/KMS/IAM, MMDB and SES. |
| Independent security and assistive review | Named independent reviewer and accessibility reviewer record findings and dispositions. |
| Hosted CI | Repository owner creates or identifies the intended GitHub repository and remote, approves a feature-branch push and PR, enables Actions and required checks with branch protection, and obtains the first green hosted run through the PR. |
| Phase acceptance | Project owner resolves or explicitly accepts outstanding findings and records approval. Phase 8b needs the owner decision. |
