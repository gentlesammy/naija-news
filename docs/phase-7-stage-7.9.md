# Stage 7.9: Protected ingress and real refresh proof

Date: 2026-11-16. Base: b52ec10 plus this implementation.
[ADR 0018](adr/0018-isolated-ingress-and-live-refresh-proof.md) records the network,
fixture, timing and cleanup decisions. P7-10/P7-11 have local cross-process evidence.
This does not enable development/production delivery, apply the live migrations,
close prior findings or establish hosted CI/owner acceptance.

## Implemented

- docker-compose.refresh.yml is standalone, with generated credentials and a unique
  project. PostgreSQL/Redis are disposable tmpfs, never development volumes. The
  fixture driver refuses other database/Redis/origin targets and nonempty seeds.
- Only nginx publishes an ephemeral 127.0.0.1 port. API/frontend/data/worker/beat
  stay private on an internal network; nginx also has an ingress-only edge network.
  Actual container bindings/membership are inspected, with no direct frontend bypass.
- The nginx policy denies normalized /internal and /internal/*, plus ambiguous
  double-encoded/separator paths. API CORS and the real socket-IP quota remain intact;
  no proxy cache, forwarded-IP trust, public proxy-fetch endpoint or quota bypass exists.
- A production Next image builds from current source and the existing dependency
  image. Runtime TypeScript is checked strictly; full host checks also cover test
  files absent from the production dependency image. A source label rejects stale
  skip-build images. It runs as node with a private writable cache.
- Delivery starts disabled. Public denial/private authentication/config rejection
  pass before fixture producers/worker/beat are enabled. Only the normal refresh
  recovery schedule runs in fixture beat; no publisher scheduler enters this stack.
- Publisher HTTP/DNS is mocked with respx and the owned RSS fixture. All seven
  ingestion stages, PostgreSQL outer commits/rollbacks, commit-only publication,
  Redis debounce/leases, real Celery broker/tasks, signed HTTP, receiver, cache and
  public page requests execute normally. Healthy delivery has no forced invalidation,
  accelerated clock, mocked dispatcher or manual polling trigger.
- The passive HTTP observer records receiver times/status without inspecting signed
  headers/body. The browser runs in a fresh owned profile and blocks page requests
  outside the fixture ingress. No user browser profile/session is inspected.
- The Python runner and PowerShell/Bash wrappers serialize the stack and verify
  cleanup of all profiles, containers and networks. Exact-project cleanup supports
  interrupted runs. No global prune or development volume deletion is used.

No backend application, API/schema, migration, generated contract, frontend UI or
publisher-handoff code changed. Playwright 1.64.1 is a pinned development-only
dependency for the real-clock banner proof. Full browser acceptance remains 7.10.

## Final cross-process result

[Current evidence](evidence/phase7/stage7.9/refresh-stack.json) records **11 passing
cases**, source/image identities, container topology and verified cleanup. The
[browser observation](evidence/phase7/stage7.9/browser-banner.json) retains actual
poll/announcement timestamps, visible text, focus and script/origin checks.

| Measurement | Actual result |
|---|---|
| Public denial | 64/64 requests return 403: 16 literal/encoded/normalized paths × GET/POST/HEAD/OPTIONS |
| Private authentication | Unsigned/wrong signature 401; Python-signed valid request 204; three unsafe configurations rejected |
| Initial state | Disposable database migrates to c650001; seed goes through all seven stages with delivery disabled |
| Cache causality | Repeated category SSR reuses the article envelope; changed HTML appears before its original expiry |
| Commit → receiver receipt | 10.026 seconds |
| Commit → receiver completion | 10.034 seconds |
| Commit → first changed category response | 10.290 seconds; conservative clock-adjusted upper bound **11.217 seconds**, under 15 |
| Commit → visible banner | 33.164 seconds; conservative upper bound **34.091 seconds**, under 60 |
| Reader snapshot | Focus preserved; new rows not inserted automatically; native refresh replaces the feed and removes cursors |
| Browser | Fresh headless Edge 157.0.4341.60 through Playwright 1.64.1; no page script errors or escaped page origins |
| Rollback | No article/count/version change, broker publication or webhook after the debounce window |
| Burst | 30 real commits in 2.247 seconds, one initial broker publication, 33 unique pending scopes, one HTTP batch in the final run, all work drained |
| Secret mismatch/retry | Real receiver 401 preserves work; corrected worker/recovery delivers 204 and drains it |
| Lost enqueue | Committed pending state survives injected publication failure; real five-second beat sweep recovers it |
| Final boundary/cleanup | Public receiver still 403 after isolated activation; all owned containers and both networks removed |

The clock check includes host request bounds and whole-second HTTP Date rounding.
These are small-fixture local timing results, not load/performance acceptance for
earlier phases. The dataset ends with 34 fixture articles; the rollback adds none.
All fixture publishers are owned mock sources; none contacts the public web.

Burst batching is per tag. Newly created story tags have different ten-second
deadlines, so other valid runs can need multiple HTTP batches. The assertion checks
one initial producer publication, collapsed pending scopes, bounded successful
batches and complete draining. It does not falsify time to force unrelated scopes
into one deadline. The final run happened to deliver one batch.

## Retained failures and corrections

All [run records](evidence/phase7/stage7.9/runs/) are retained, including failures:

1. Internal-only ingress had no usable published port on Docker Desktop (:0).
   Added an ingress-only edge network. Gunicorn's control socket also needed /tmp
   because the source mount is read-only. No application/data service gained a port.
2. An interrupted execution timed out during migration; cleanup passed. Later runs
   completed the same migration chain on new disposable databases.
3. The rollback observer retained a rolled-back Article and forced the later
   FetchRun log commit to fail. Its after_rollback handler now discards that state.
4. Default Compose down omitted inactive delivery-profile services, leaving two
   fixture containers. Both affected projects were cleaned up, and the runner now
   enables all profiles for teardown and verifies network removal. Recovery evidence
   is retained alongside the original failed cleanup results.
5. One run rejected multiple burst HTTP batches even though 30 commits correctly
   produced one broker message. Replaced that incorrect assumption with the actual
   per-tag protocol checks described above; the original failed run remains visible.

The final run passes every case and cleanup. Low host memory was observed (about
480 MiB free); only related development frontend/API/worker/beat services were
temporarily stopped, preserving PostgreSQL/Redis and all data volumes. Unknown host
processes and unrelated Docker resources were untouched. The browser connector
failed before startup with Windows sandbox access denied; the owned Playwright
fallback successfully ran the real browser test.

After verification, all six original development services were restored; API,
worker, beat, PostgreSQL and Redis report healthy, and frontend home returns 200
with visible news shell and no Next error marker. The worker reports
REVALIDATION_ENABLED=False, and a read-only database check still reports c410001.
No temporary refresh containers or networks remain. Live search/image-retirement
migrations and actual delivery activation remain separate operational work.

## Run and operate

Current quality checks: 347 frontend tests in 24 files pass (92.38s), as do
frontend lint, strict types, formatting and generated contracts. The existing
backend signing-protocol module passes 36 tests (6.58s). New Python helpers pass
Ruff lint/format; Node observer syntax and both shell wrappers pass syntax checks.
The production fixture Next build passes. The high-severity dependency audit gate
passes with one existing moderate finding, using Node's system CA without disabling
TLS verification. Full aggregate CI and mandatory backend integration are deferred
to Stage 7.10, not claimed green here; backend application/schema code is unchanged.

Prerequisites: Docker Compose, the current naijanews-backend:dev and
naijanews-frontend dependency images, Python 3, and frozen-lockfile frontend dev
dependencies. Rebuild the shared frontend dependency image when production
dependencies change. The proof image is separate and adds about 80 MiB of layers
to the reused local frontend image in this environment.

Windows defaults to an installed Edge browser, using a fresh profile. Linux needs
Playwright Chromium: from frontend run corepack pnpm exec playwright install chromium
(and the platform browser system dependencies). No browser download was required here.

```powershell
# From the root. This performs its own gates, isolated activation and cleanup.
./infra/scripts/verify-refresh-stack.ps1
# Equivalent, useful for a source-matching already built fixture image:
python infra/scripts/verify-refresh-stack.py --skip-build
# Linux/Bash or GNU Make:
bash ./infra/scripts/verify-refresh-stack.sh
make test-refresh
```

Do not combine this file with development Compose. No manual fixture credentials
are needed: the runner generates them in child environments and suppresses them
in logs. Source fingerprint mismatch makes skip-build fail. Serialize this proof
with builds, frontend tests and backend acceptance runs on this host.

If an interrupted run leaves resources, use its exact printed project identifier:

```powershell
python infra/scripts/verify-refresh-stack.py --cleanup-project naijanews-refresh-012345abcdef
```

The shown identifier is an example: substitute only the actual owned run's value.
The cleanup command accepts exactly the generated project grammar, uses all profiles,
checks exact Docker labels, and removes no images or unrelated resources. It uses
fresh throwaway configuration values for teardown, not the removed stack's credentials.
Command/stack logs and temporary browser artifacts stay in ignored backend/test-results.

For a real environment, first complete its backup/migration and protected-ingress
rollout; local proof does not verify that deployment. Configure matching server-only
REVALIDATION_SECRET values and the private fixed REVALIDATION_FRONTEND_ORIGIN.
Prove external denial with no published frontend bypass, then explicitly enable
REVALIDATION_ENABLED and recreate every producer/worker/beat process using the new
configuration. Record that activation separately. Editing .env alone does not reload
already running processes. Development delivery remains disabled by this stage.

To disable delivery, set REVALIDATION_ENABLED=false and recreate all affected
producers/workers/beat; keep nginx denial. Preserve Redis pending state, rather than
flushing unknown jobs. Cache deadlines and global polling remain the fallback while
delivery is off. The disposable runner disables its own environment by stopping
and removing its complete project in finally.

Stage 7.10 still owns full browser/axe/Lighthouse/assistive/responsive and Phase 3–6
mandatory integration acceptance. Five inherited dynamic404 visibility failures,
the existing moderate dependency finding and earlier API performance failures remain
open. No remote/hosted CI result or owner phase sign-off is claimed.
