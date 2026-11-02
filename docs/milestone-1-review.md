# Milestone 1 remediation and sign-off evidence

Date: 2026-10-28 (Africa/Lagos). Scope: the four foundation review findings only.

**Conclusion: all four findings are resolved; Milestone 1 is ready for user sign-off. Milestone 2 has not started.**

## Root causes and fixes

| Issue | Root cause | Resolution |
|---|---|---|
| Health API | Routes serialized bare health reports. Readiness returned a 503 tuple using the success schema, bypassing the central problem handler. The default OpenAPI error response also used the wrong media type. | Successes now use the documented data/meta envelope. The service raises ServiceUnavailable with sanitized dependency checks. Marshmallow success/problem schemas and explicit problem media types describe the runtime contract. Both paths are unchanged. |
| Redis lifecycle | The shared extension object overwrote a mutable global client whenever another Flask app was created. | Clients and pools belong to app.extensions and the accessor uses current_app. A weak finalizer disposes each app's client on app collection/process exit. Explicit idempotent disposal is available only for a retired, drained app. No request/context teardown disconnects a shared pool. |
| Beat health | Compose started Beat without a healthcheck. Process existence or Redis connectivity alone cannot show scheduler progress. | A small PersistentScheduler subclass writes an atomic monotonic heartbeat after completed ticks. Sleep is capped at 10 seconds even when idle; the probe accepts 90 seconds of age. Missing, invalid, non-finite, future, or stale timestamps fail. Startup removes old markers; lazy introspection preserves the running scheduler's marker; shutdown removes it. |
| Pytest imports | The backend was never installed. python -m pytest happened to include the working directory, whereas the console entry point did not. | Added explicit setuptools package discovery and a pinned PEP 517 build backend. The Docker dev image and documented host setup install the backend in editable mode. No manual sys.path edits, pytest pythonpath option, or PYTHONPATH override. |

The application-scoped extension approach follows [Flask's extension guidance](https://flask.palletsprojects.com/en/stable/extensiondev/). Installing the project follows [pytest's integration guidance](https://docs.pytest.org/en/7.0.x/explanation/goodpractices.html?highlight=rerun). Celery scheduler behavior and Redis close semantics were checked against the locally installed, pinned versions before implementation.

## Contract

- GET /api/v1/health: HTTP 200 application/json with data containing status, service, version, UTC time; meta is an empty object. No dependency access.
- GET /api/v1/health/ready: HTTP 200 application/json with data.status = ok and database/Redis checks, plus empty meta.
- If either dependency fails: HTTP 503 application/problem+json with numeric status 503, service_unavailable code, problem details, request ID, and top-level checks. Failure details expose only exception classes.
- Default errors are documented as application/problem+json.
- The generated docs/openapi/v1.json is checked against the runtime OpenAPI in a regression test.
- This is a correction to the documented, not-yet-approved Milestone 1 contract. No endpoint was renamed.

## Files changed

Application and contract:

- backend/app/api/v1/health.py
- backend/app/schemas/health.py
- backend/app/services/health.py
- backend/app/extensions.py
- backend/app/core/__init__.py (new)
- backend/app/core/beat.py (new)
- backend/export_openapi.py (new)
- docs/openapi/v1.json (new generated artifact)

Packaging and Docker:

- backend/pyproject.toml
- backend/Dockerfile
- backend/.dockerignore
- docker-compose.yml
- .gitignore

Tests:

- backend/tests/api/test_health.py
- backend/tests/api/test_health_contract.py (new)
- backend/tests/unit/test_app_factory.py
- backend/tests/unit/test_redis_lifecycle.py (new)
- backend/tests/unit/test_beat_health.py (new)
- backend/tests/unit/test_packaging.py (new)
- backend/tests/integration/test_dependencies.py

Documentation:

- AGENTS.md
- architecture.md
- README.md
- docs/milestone-1-review.md (this report replaces the initial review)

No database schema, ingestion, article CRUD, S3 integration, or frontend implementation was added. The existing local Redis port 6381 was preserved.

## Regression coverage

The suite grew from 37 to 62 cases (25 added), with existing health and integration expectations updated.

- Health: exact envelope, success and failure status/media types, request ID, both individual dependency failures, both dependencies down, Marshmallow validation, OpenAPI response references and media types, committed contract equality.
- Redis: separate clients and pools for distinct configurations, nested app contexts restore the correct client, access requires an app context, request/context exit preserves active pools, disposal is idempotent and isolated, app collection closes its client.
- Beat: empty and distant schedules remain healthy, missing/corrupt/non-finite/stale/future markers fail, stalled/failed ticks do not produce fresh health, close clears the marker, lazy inspection leaves it alone, startup discards stale state.
- Packaging: installed distribution metadata exists and an isolated Python interpreter imports the backend from outside the checkout.

Before the fixes, the focused health/Redis/packaging run produced 9 failures and 4 passes. The Beat regression module failed collection because the implementation was absent. The direct pytest command had already failed in both an exec container and a one-off run container during the original review.

## Actual validation results

| Environment/check | Result |
|---|---|
| Docker Linux, Python 3.12.16, pytest -v | 62 passed in 9.44 s; zero skips |
| Docker Linux, Python 3.12.16, python -m pytest -v | 62 passed in 14.97 s; zero skips |
| Windows host, Python 3.14.7, pytest -q from backend/ | 62 passed in 17.00 s; zero skips |
| Windows host, Python 3.14.7, python -m pytest -q from backend/ | 62 passed in 17.84 s; zero skips |
| Real PostgreSQL/Redis integration | Passed in all four suite runs; test URLs explicitly set to local Compose dependencies |
| Ruff lint and format | Passed; 33 Python files formatted correctly |
| Docker Compose configuration | Valid |
| Docker dev image build/editable installation | Passed |
| Flask startup and route listing | Passed; existing health paths preserved |
| Live HTTP health/readiness | 200 with exact data/meta envelopes and request IDs |
| Live OpenAPI | Matches generated artifact |
| Real failed DB/Redis connections, one at a time | 503 problem+json; other dependency stays healthy |
| Worker via Redis broker/result backend | health.ping returned pong |
| Temporary due scheduled task | Custom scheduler dispatched health.ping through Redis; worker returned pong; no permanent schedule was added |
| Beat stall injection | Sent STOP to this project's Beat, observed Docker unhealthy and probe exit 1; always resumed with CONT |
| Beat recovery | Docker returned to healthy and probe exit 0 after resuming |
| Migration startup | Exited successfully |

The initial and final runtime checks confirm API, PostgreSQL, Redis, worker, and Beat health. The one-shot migrate container exits 0, as intended. Services are left running for inspection.

## Dependencies, limits and remaining risks

- Only new dependency: setuptools==80.9.0, pinned in build-system.requires, used for package builds/editable installation. No new runtime dependency.
- Beat health means recent scheduler-loop progress, not proof every periodic task was delivered or completed. Worker failures, broker outages and queue backlog still need task-level monitoring when periodic jobs are introduced. The separate scheduled-ping check demonstrated execution during this verification.
- Docker waits for the 90-second heartbeat allowance and consecutive failed probes. Long process suspension or a blocking scheduler tick can make it unhealthy. Health status itself does not restart a container.
- Explicit Redis close_app must only be called after that app's requests/tasks have drained. Normal request and worker operation do not invoke it.
- Any local consumer of the previous incorrect bare health body must read the health payload under data.
- Full make ci, frontend type generation and admin OpenAPI generation are not applicable yet: their tooling/features belong to later milestones. The public OpenAPI was generated and verified without implementing those milestones.
- The workspace has no Git metadata, so a branch, commit, Git diff, or PR could not be created. The generated contract is saved in the workspace for the eventual commit.
- No known blocker remains for the four authorized Milestone 1 fixes. Production deployment/hardening remains outside this milestone.

Stop here pending user sign-off. Do not begin Milestone 2.

## 2026-10-29 foundation follow-up

The earlier conclusion above remains historical. A new review found an unused `typing.cast` import and an unused mypy suppression in `backend/app/extensions.py`. Both were removed without changing runtime behavior. The fix also clears the two known Milestone 2 step 1 lint/type failures; At that follow-up, `backend/app/py.typed` was still missing. It was added later on 2026-10-29 during Milestone 2 step 1, which is now complete.

Verification after the cleanup: Ruff lint and format pass, strict mypy passes on 20 application modules, all six import-linter contracts pass, and the focused Redis/health suite passes (10 tests). The full Docker suite passed against real PostgreSQL and Redis (62 tests). The Python 3.12 container also passed Ruff lint and format, strict mypy, and all six import contracts. Live health, readiness, and OpenAPI endpoints each returned 200 with a request ID on health. Milestone 2 remains in progress.
