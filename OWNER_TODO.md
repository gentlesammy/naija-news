# Human owner TODO for Phase 9

Start with the Phase 8 decision. For each completed item, add the date and the decision, delegate, or evidence link beside the checkbox. Keep credentials and recovery codes in their designated secure stores.

## Now — settle scope, people, and repository access

- [ ] Review the [Phase 8a release ledger](docs/phase-8a-verification.md) and record your acceptance decision or remaining blockers.
- [ ] Decide when to complete Phase 8b, the editorial dashboard. If Phase 9 preparation should begin earlier, list the specific stages you authorize.
- [ ] Name at least two people who will hold the application owner role at launch (D14/D22).
- [ ] Name the deployment operator and identify who can approve AWS spending, production changes, DNS cutover, and rollback.
- [ ] Name the incident responder and specify where operational alerts should go.
- [ ] Assign an independent reviewer for the [admin security findings](docs/security/phase-8a-asvs.md).
- [ ] Assign a reviewer for manual screen-reader and password-manager checks.
- [ ] Create or identify the GitHub repository and record its URL.
- [ ] Authorize the feature-branch push and pull request for the outstanding milestone work.
- [ ] Have the repository administrator enable GitHub Actions, branch protection, and required checks. Record the first green hosted run.

## Before provisioning AWS

- [ ] Identify the AWS account and disposable test environment. Confirm the region (D11). The proposed region is Ireland, `eu-west-1`.
- [ ] Choose or register the public site domain. Record the DNS provider and the person authorized to update its records (D12).
- [ ] Confirm the operator has the scoped AWS access needed for the test deployment.
- [ ] Review the proposed resources, cost, and cleanup plan. Authorize the disposable AWS deployment.
- [ ] Agree with the operator on the load-test traffic mix and duration, when the recovery timer starts and stops, and who will confirm test alerts arrived.

## Before enabling admin access and email

- [ ] Decide whether the admin site and API will be publicly reachable with mandatory TOTP or also restricted by VPN or IP allowlist (D20).
- [ ] Confirm the security-email provider, sending region, and sender address (D21). Amazon SES is proposed.
- [ ] Assign sender-domain verification and approve one test delivery to a controlled recipient.
- [ ] Have each named owner enroll their own authenticator, sign in independently, and confirm secure custody of their recovery codes. [Bootstrap and recovery procedure](docs/phase-8a-handoff.md)

## Before production launch

- [ ] Obtain legal review of the publisher excerpt, outbound-link, and takedown practices (D15). Record any launch conditions.
- [ ] Review independent security, manual accessibility, dependency, and performance findings. Record which need fixes before launch and who owns each outstanding item.
- [ ] Review the operator's staging evidence against the [Phase 9 acceptance matrix](milestone9_plan.md#acceptance-matrix). Confirm a fresh-host restore within one hour, data loss within 24 hours, receipt of all three test alarms, and sustained 200 requests/second on cached and uncached public reads.
- [ ] Approve the specific production Terraform plan and release revision after reviewing the backup and rollback procedure.
- [ ] Give explicit approval for the DNS cutover window and confirm who can order rollback.

## After cutover

- [ ] Confirm the operator observed public HTTPS, admin access, the first ingestion, a successful backup, and alert delivery.
- [ ] Assign ongoing responsibility for AWS costs, incidents, certificate renewal, key rotation, and quarterly restore rehearsals.
- [ ] Record the Phase 9 acceptance decision and link the release evidence or list the remaining blockers.
