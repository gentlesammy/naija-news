# Milestone 9 — AWS deployment and production hardening

**Status:** Proposed implementation plan. Phase 8a has local evidence and open release gates. Phase 8b covers the editorial operations dashboard and has its own acceptance and owner decision. Record its disposition before scheduling Phase 9 implementation. Production Terraform apply requires explicit approval.

## What this phase delivers

A reproducible single-host release of Flask, Celery, Next.js, PostgreSQL and Redis. An operator should be able to create the infrastructure from a reviewed Terraform plan, deploy a specific revision through SSM, serve the site over HTTPS, detect an ingestion outage, and recover the service on a fresh host. The acceptance targets are a site security-header grade of A, 200 public read requests/second, recovery within one hour and at most 24 hours of data loss. The architecture's owner revision retires the old media hostname, CloudFront/OAC distribution and associated grade check. S3 remains in scope for database backups. [Architecture §§14–15 and owner revision](architecture.md) · [ADR 0011](docs/adr/0011-category-icons-replace-publisher-images.md)

## Existing implementation to build on

| Foundation | Phase 9 work |
|---|---|
| [Development Compose](docker-compose.yml), [backend Dockerfile](backend/Dockerfile), [frontend Dockerfile](frontend/Dockerfile) | Reuse the service entry points and one-shot Alembic migration. Build the production Next.js application and replace development commands, mounts and published ports in the production topology. |
| [Public ingress lab](docker-compose.refresh.yml), [admin HTTPS lab](docker-compose.admin-acceptance.yml) | Reuse their network, refresh and browser assertions. Supply real DNS, certificate renewal, persistent storage and production identities separately. |
| [CI workflow](.github/workflows/ci.yml), [benchmark profile](docker-compose.benchmark.yml) | Retain existing correctness, audit, schema and browser checks. Add image publication, deployment verification and an ingress load profile. Hosted execution still needs repository configuration. |
| [Phase 8a operator handoff](docs/phase-8a-handoff.md) | Carry forward runtime grants, separate keyrings, country dataset verification, named owners, session recovery and SES checks. Re-read the Alembic head at release time. |
| [Project instructions](AGENTS.md), [project README](README.md), [Phase 8a plan](milestone8a_plan.md) | Use Terraform under `infra/aws/`, instance roles, isolated test resources, and separate local, hosted, deployed and owner-accepted evidence. |

## Stage overview and dependencies

Paths for new infrastructure and scripts below are proposed deliverables.

| Stage | Deliverable | Depends on |
|---|---|---|
| 9.0 | Release baseline, decisions and acceptance contract | Prior phase dispositions |
| 9.1 | Production images and Compose runtime | 9.0 |
| 9.2 | Same-origin nginx, TLS and ingress tests | 9.1 |
| 9.3 | Terraform state, network, EC2 and SSM access | 9.0 |
| 9.4 | ECR, runtime IAM, secrets and recovery storage | 9.3 |
| 9.5 | Tested multi-architecture release images | 9.1, 9.4 for publication |
| 9.6 | Repeatable deploy, migrations and rollback | 9.2, 9.4, 9.5 |
| 9.7 | Nightly dumps, weekly snapshots and restore drill | 9.4, 9.6 |
| 9.8 | CloudWatch, Sentry and tested alerts | 9.6 |
| 9.9 | Production-shaped security and workflow acceptance | 9.6–9.8 |
| 9.10 | Cached and uncached public API load acceptance | 9.8, 9.9 |
| 9.11 | Approved cutover and operator handoff | 9.7–9.10 |

### Stage 9.0 — Establish the release contract

**Primary deliverable:** `docs/phase-9-baseline.md`.

1. Record the revision, migration head, target account, environment, region (D11 recommends Ireland), domain and DNS authority (D12). Identify who can approve spend, production apply, DNS cutover and rollback.
2. Record D15 legal review for the current excerpt/link model, D20 admin exposure, D21 mail settings and D14/D22 owner custody. Carry forward Phase 4/5 performance, Phase 7 accessibility/performance and Phase 8 security findings with owners and dispositions.
3. Agree on the traffic mix, sustained measurement interval, latency reporting, recovery clock and alert recipients before taking measurements. Establish how nginx affects the existing socket-IP quotas and document any proposed change to the trusted peer boundary for review.

**Done when** each launch decision has a disposition and owner, acceptance measures are reproducible, and missing prerequisites identify the stage they block.

### Stage 9.1 — Build the production runtime

**Primary files:** backend and frontend Dockerfiles, proposed `docker-compose.prod.yml`.

1. Pin reviewed base image digests. Run Gunicorn and a built Next.js server with production settings. Share the backend image among the API, migrator, workers and beat. Set resource limits for the target 2 vCPU/8 GB host.
2. Configure durable PostgreSQL storage on encrypted EBS, Redis authentication/persistence, two workers with the required queues, and one beat scheduler. Wire readiness and the existing scheduler-loop health check. Keep app and data services private.

**Done when** a disposable production profile starts from empty volumes, reaches readiness, ingests an approved fixture and survives a service restart with its database intact. Inspect the rendered Compose configuration and published ports.

### Stage 9.2 — Serve one HTTPS origin

**Primary files:** production nginx and certbot configuration under `infra/`, ingress smoke checks.

1. Route public pages and admin pages to Next.js and API requests to Flask. Deny external `/internal/*` while preserving the signed private refresh path. Set canonical origins, sanitize incoming forwarding headers and verify the actual peer seen by each limiter.
2. Implement initial ACME challenge handling, HTTP-to-HTTPS redirect, renewal, certificate reload and expiry reporting. Preserve per-response admin CSP nonces, secure cookies, CSRF, public CORS and cache headers across the proxy.

**Done when** isolated HTTPS/browser and renewal rehearsals pass, forged forwarding headers have no authority, and only nginx exposes ports 80/443. Verify the real certificate and DNS after provisioning.

### Stage 9.3 — Provision the host through Terraform

**Primary files:** `infra/aws/` state bootstrap, network, compute and instance initialization.

1. Define encrypted, access-controlled Terraform state with locking and a documented bootstrap path. Parameterize account, region and environment. Provision an Elastic IP, security group, encrypted 50 GB gp3 disk and a Graviton `t4g.large`. Keep the documented `t3.large` fallback tied to a measured ARM compatibility issue.
2. Install Docker/Compose and establish SSM Session Manager access through the instance profile. Require IMDSv2. Configure ingress for 80/443 and manage DNS through the chosen provider's automation.

**Done when** format, validation and plan review pass locally, and an approved disposable AWS apply from scratch demonstrates SSM access, a closed port 22, encrypted storage and an empty follow-up plan. Record cleanup and cost.

### Stage 9.4 — Provision release identities, secrets and storage

**Primary files:** `infra/aws/` IAM, ECR, Parameter Store, backup bucket and DLM policies.

1. Separate CI image publication, deployment invocation, runtime reads and restore privileges. Scope ECR pulls, SSM SecureString paths, KMS access, backup prefix access, telemetry and approved SES sending. Use short-lived CI credentials and an instance role. Verify which containers can reach role credentials.
2. Create private ECR repositories, encrypted versioned S3 backup storage with a 30-day lifecycle covering noncurrent versions, and weekly DLM snapshots of the database disk. Define the secret inventory and protected injection procedure. Keep plaintext credentials out of Terraform inputs persisted in state, build layers and logs.

**Done when** authorized operations succeed and out-of-scope reads/writes are denied in the target test account. Verify bucket policies, version expiration, snapshot selection and runtime identity without logging secrets.

### Stage 9.5 — Publish a release by digest

**Primary files:** release workflow under `.github/workflows/`, release manifest.

1. Gate image publication on repository checks. Build and smoke-test Linux ARM64 and AMD64 images, including native dependencies. Record source revision, image digests, migration head, scan results and the previous compatible release.
2. Publish to ECR using the scoped CI identity. Exercise a pull and startup on the target architecture. Retain the images needed for rollback.

**Done when** an authorized hosted run produces a manifest from a specific revision and the host starts those exact digests. Local builds provide preliminary evidence until hosted execution is available.

### Stage 9.6 — Deploy, migrate and roll back

**Primary files:** `infra/scripts/deploy.sh`, SSM invocation and deployment smoke checks.

1. Serialize deployments. Verify target identity, free space, release manifest, backup and schema compatibility. Render required parameters atomically into a restricted host environment file. Keep migration credentials separate from API/worker credentials.
2. Drain incompatible writers, run the one-shot migration, apply the reviewed runtime grants and start the release in dependency order. Gate traffic on readiness and public/admin smoke checks. Seed approved reference data idempotently. Verify real ingestion supplies headlines and categories before activating refresh or mail for the environment.
3. Rehearse a failed migration, failed readiness and repeated deployment of the same revision. Roll back compatible application images by digest. When schema/data are incompatible, invoke the rehearsed restore procedure.

**Done when** Terraform provisioning followed by SSM deployment produces a working HTTPS site without manual console configuration. A failed migration leaves writers stopped or on a verified compatible release. Record recovery steps and observed interruption.

### Stage 9.7 — Rehearse disaster recovery

**Primary files:** backup and restore scripts under `infra/scripts/`, schedules and recovery runbook.

1. Schedule nightly consistent `pg_dump` uploads. Record checksum, schema revision, completion time and object version. Alert on failed or stale backups. Verify a weekly EBS snapshot exists and protect the keys required to recover encrypted factors.
2. Restore onto a fresh isolated instance using the release manifest, snapshot and appropriate dump. Keep fetches, external mail and refresh delivery controlled during the drill. Validate rows, extensions, audit permissions, account recovery and public reads before resuming jobs.

**Done when** a timed restore reaches working application readiness within one hour and the recovered data is at most 24 hours old. Record timestamps, failed trials, operator and the next quarterly rehearsal.

### Stage 9.8 — Detect service and ingestion failures

**Primary files:** CloudWatch agent, alarms and notifications in `infra/aws/`, Flask/Celery/Next.js Sentry configuration as applicable.

1. Collect CPU, memory, disk and container logs. Preserve request/task IDs and release revisions. Test scrubbing of cookies, auth proofs, invitation URLs, DSNs and publisher content before enabling external error reporting.
2. Emit distinct signals for readiness, a newly committed article, worker backlog and beat progress. Configure disk usage above 80%, failed readiness and 30 minutes without new articles. Define missing-data behavior so a silent collector is visible.

**Done when** controlled staging exercises trigger all three alarms, reach the named recipient and clear after recovery. A redacted test error reaches Sentry and can be correlated with a release and log event.

### Stage 9.9 — Verify the exposed deployment

**Primary deliverable:** deployed security and functional acceptance report.

1. Verify DNS, certificate chain and renewal, a site grade A on securityheaders.com, exposed ports, SSM access and instance-role operation. Retest external internal-route denial, admin framing/caching, CSRF, TOTP, revocation and public quota behavior through the actual ingress.
2. Run seeded public browse/search/handoff and signed refresh journeys. Check the accepted Phase 8b workflows with controlled accounts. Verify least-privilege PostgreSQL access, two-owner recovery and one approved SES delivery before general activation.

**Done when** the report binds each check to the tested hostname, revision and image digests. Record failed, deferred and human-reviewed items with owners.

### Stage 9.10 — Prove public read capacity

**Primary files:** production-shaped load profile and result ledger alongside the existing benchmark tools.

1. Use an authorized isolated target with representative data and the real nginx, Flask, Redis and PostgreSQL configuration. Exercise measured hits and genuinely uncached reads. Record cache evidence and per-route results. An agreed sustained interval must cover quota windows.
2. Provide enough independently attributable load clients for the enforced quotas. First prove the proxy/limiter sees their intended identities and that over-quota traffic still gets 429. A shared proxy identity that caps aggregate traffic is a deployment finding. Resolve it through the reviewed ingress contract before claiming capacity.

**Done when** both cached and uncached scenarios sustain 200 completed requests/second without errors for the agreed interval. Retain offered/completed rates, status counts including 429/5xx, timeouts, p50/p95/p99, saturation and recovery. Report prior endpoint latency targets separately.

### Stage 9.11 — Cut over and hand off operations

**Primary deliverables:** Phase 9 verification ledger, operator runbook and release decision.

1. Reconcile the acceptance matrix with actual evidence, outstanding security findings, legal review, prior phase dispositions and named responders. Obtain explicit production apply and cutover approval. Recheck the backup, rollback target and DNS plan.
2. Deploy the verified release, repeat external smoke checks and observe the first ingestion, backup and alert delivery. Hand over deploy/rollback, SSM access, key rotation, TLS renewal, restore, incident response, cost ownership and quarterly drill scheduling.

**Done when** the operator can repeat the procedures, production observations are recorded, and the owner records acceptance or the outstanding launch blockers.

## Acceptance matrix

| ID | Required evidence | Stage |
|---|---|---|
| P9-01 | Fresh Terraform apply and SSM deployment reach trusted HTTPS without console edits | 9.3–9.6, 9.9 |
| P9-02 | Only 80/443 exposed, port 22 closed, SSM shell verified | 9.2, 9.3, 9.9 |
| P9-03 | No static AWS keys, scoped role access to backup S3, denial outside scope | 9.4, 9.9 |
| P9-04 | Site grade A, trusted TLS, renewal and private admin/refresh boundaries | 9.2, 9.9 |
| P9-05 | Nightly versioned 30-day dumps, weekly snapshots, fresh-host restore ≤1 h and recovery point ≤24 h | 9.4, 9.7 |
| P9-06 | CloudWatch alarm transitions and delivery for all three conditions, redacted Sentry event | 9.8 |
| P9-07 | Cached and uncached sustained 200 req/s with zero errors under enforced policy | 9.10 |
| P9-08 | Release provenance, migration failure recovery, operator handoff and owner disposition | 9.5, 9.6, 9.11 |

## Stages that can be implemented together

| Batch | Stages | Review boundary |
|---|---|---|
| A | 9.0 | Decisions, prior gates and measurement contract |
| B | 9.1–9.2 | Disposable production runtime and HTTPS |
| C | 9.3–9.4 | Terraform plan, identities and authorized sandbox provisioning |
| D | 9.5–9.6 | One traceable release and a repeatable deployment |
| E | 9.7–9.8 | Timed recovery and observable failures |
| F | 9.9–9.10 | Security and capacity evidence on the deployed topology |
| G | 9.11 | Production decision and handoff |
