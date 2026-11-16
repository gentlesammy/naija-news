# ADR 0018: Isolated ingress and live refresh acceptance

Date: 2026-11-16. Status: implemented for Stage 7.9; environment activation is
separate. Extends [ADR 0012](0012-public-frontend-integration.md) and
[ADR 0017](0017-guarded-news-cache-and-global-update-banner.md).

## Network and data boundary

Use docker-compose.refresh.yml as a standalone file with a unique generated
project. Never merge it with development Compose. PostgreSQL and Redis use tmpfs,
no development data volumes or environment files. Backend/docs mounts are read-only.
The fixture entry point rejects any database other than phase7@postgres/phase7_refresh,
any Redis host other than redis, or a different internal receiver origin. It refuses
to seed a nonempty publisher database. These are test guards, not application settings.

Nginx is the only service with a published port, bound to 127.0.0.1 and selected
ephemerally. The app, data services, producer, worker and beat use an internal-only
network. Nginx also uses an ingress-only edge network: Docker Desktop did not assign
a usable published port when ingress had only an internal network. Actual container
port bindings and network membership are inspected in acceptance; configuration
files alone do not prove isolation. The ordinary direct-port development stack
remains a different exposure profile.

The nginx rule returns 403 for normalized /internal and /internal/*, case-insensitively.
Nginx [location matching](https://nginx.org/en/docs/http/ngx_http_core_module.html#location)
uses a normalized URI, including percent decoding, dot-segment resolution and slash
compression. The raw path also rejects double encoding and ambiguous encoded query,
fragment, semicolon and backslash separators, including literal backslashes. Query
strings do not enter that raw-path rule. Real HTTP checks exercise encoded/normalized
forms and GET/POST/HEAD/OPTIONS, including after delivery activation. API requests
retain the existing CORS and socket-IP quota behavior; no forwarding-header trust
or limiter exception is introduced. No proxy cache extends response freshness.

This is a local HTTP acceptance ingress, not production TLS/AWS provisioning or
proof that another deployment is protected. Do not expose the frontend directly
in a deployment that enables delivery.

## Production frontend and normal delivery

The acceptance image reuses the existing frontend dependency image and builds
current source in production mode with same-origin browser API access. The build
strictly typechecks runtime TypeScript; unit-test-only files/config are excluded
inside this production image because the dependency image omits test tools. Full
host typechecking, lint and unit tests still validate those files separately.
A source fingerprint label prevents skip-build from testing a stale image. The
image runs as node, with its own writable tmpfs cache. A fixture-only passive HTTP
observer records receiver receipt/completion timestamps and status, without reading
packet headers/body, replacing the handler or logging secrets. Runtime receiver
and cache code are unchanged.

Initially delivery is disabled everywhere. Run migrations and ingest the seed in
the disposable database, then prove public denial, private unsigned/wrong-signature
rejection, valid signed delivery, and invalid secret/origin configuration rejection.
Only after those gates pass does the runner enable automatic fixture producers,
Celery worker and beat. Backend API rate limiting remains enabled. Beat retains
only the normal five-second refresh recovery schedule; no live feed scheduler is
attached to the fixture dataset.

Publisher DNS/HTTP is mocked at the existing SSRF fetch boundary using respx and an
owned RSS fixture. All seven ingestion stages, PostgreSQL commits/rollbacks,
post-commit registrar, Redis debounce/leases, Celery broker/tasks, fixed-origin
signed HTTP, receiver, Next cache and public nginx reads run normally. Passive
commit/publish observers record actual events. Failure injections are confined to
explicit rollback, lost enqueue and mismatched signing-secret cases; healthy
delivery uses no direct invalidation call, mocked dispatcher or accelerated clock.

## Timing and browser evidence

Warm category HTML and confirm that repeated server reads reuse its first-page
article envelope. Record API freshness and verify that the changed page becomes
visible before that original deadline, so TTL fallback cannot masquerade as webhook
delivery. Measure outer commit, receiver receipt/application, the next category
response and visible announcement using real clocks. Check host/server clock bounds
and report conservative upper timing bounds, including HTTP Date rounding.

Playwright 1.64.1 is pinned as a development-only browser library. The in-app browser
connector failed before startup with Windows sandbox access denied; the repeatable
runner instead launches an owned, fresh headless browser profile. Windows defaults
to installed Edge; Linux defaults to Playwright Chromium. Record the actual browser
version. This does not inspect an existing user profile or session. Browser traffic
is restricted to the owned ingress, with script errors, visible-tab state, polite
banner text, focus preservation, unchanged rows and native refresh checked. No
fake clock, manual poll trigger or automatic row insertion clears the 60-second gate.
Full Playwright/axe/Lighthouse and other browser journeys remain Stage 7.10.

## Cleanup and operation

Credentials are generated in child environments and scrubbed from retained command
logs. No real secret or activation flag is written into the development .env.
Serialize builds, backend tests and browser stacks on this memory-constrained host.
Stop only related development services when needed and restore them after checks.

Always tear down with all Compose profiles enabled. Default down leaves known but
inactive delivery-profile services alive; an earlier failed cleanup exposed this.
The final runner checks actual container and network labels after teardown and
includes an exact-project cleanup mode for interrupted runs. It never performs a
global prune or removes development volumes. Preserve failed run evidence separately
from the current result. Cleanup success is required for an overall passing run.

Operators run the wrapper; it owns activation and disable/teardown in its disposable
stack. Enabling delivery in the real environment still requires its own migration,
backup, protected-ingress and activation record. Local proof does not grant a
performance waiver, close earlier 404/audit findings, establish hosted CI or replace
owner sign-off. Actual results and commands are in the
[Stage 7.9 report](../phase-7-stage-7.9.md).
