# Milestone 2 — Tooling and Frontend Shell

> **Source:** architecture.md §15, Phase 0, Milestone 2  
> **Status (2026-11-02):** **Complete.** Steps 1-7 are implemented, git repository is initialized with pre-commit hooks installed and active, Gitleaks git-history secret scanning passes with 0 leaks, the optimized Docker images (`naijanews-backend:dev` and `naijanews-frontend:latest`) are built and running healthy in Docker Compose, and all backend and frontend quality checks, tests, builds, and audits pass.

## What Milestone 2 delivers

Per the architecture, this milestone adds:

1. **CI pipeline** — GitHub Actions workflow (`ci.yml`) that runs:
   - `ruff check` + `ruff format --check` (Python lint + format)
   - `mypy --strict` on `app/` (Python type checking)
   - `import-linter` contracts enforcing §5 import boundaries
   - `pytest` (unit + API tests, no DB required)
   - `pip-audit` (Python supply-chain)
   - `bandit -r app -q` (Python security)
   - `ESLint` + `tsc --noEmit` (frontend lint + typecheck)
   - `Vitest` (frontend unit tests)
   - `gitleaks git` (Git-history secret scanning)

2. **Pre-commit hooks** — `.pre-commit-config.yaml` running ruff, gitleaks, and ESLint on staged files

3. **Makefile** — Thin wrappers around `docker compose` commands (Windows-compatible documentation, but Makefile targets wrap docker compose)

4. **Next.js placeholder page** — Calls the health endpoint server-side and displays the status

5. **`frontend` service in Compose** — Next.js dev server in `docker-compose.yml`

## Acceptance criteria

- CI fails on any lint, type, import-boundary, test, or audit error
- The Next.js placeholder page renders and shows the API health status

## Storage optimization

The stopped NaijaNews frontend container and its 1.17 GB image were removed. Two verified NaijaNews BuildKit cache records (about 935 MB total) were pruned without touching other projects or the Postgres/Redis volumes. The frontend image now installs only dependencies needed by the Next dev server; backend Compose services share one image tag instead of keeping separate build copies. Generated host frontend dependencies and caches were cleared after verification to recover C: space. Host free space can lag behind Docker cache deletion while its virtual disk releases blocks.

## Implementation plan

### Step 1: Backend tooling additions — complete (2026-10-29)
- Add `mypy`, `import-linter`, `pip-audit`, `bandit` to dev dependencies
- Configure `mypy` in `pyproject.toml` (strict on `app/`)
- Configure `import-linter` contracts in `pyproject.toml` (§5 boundaries)
- Add `py.typed` marker
- Ensure `ruff` and `mypy` pass on existing code (fix any issues)

All four dev tools are pinned in `backend/pyproject.toml` and `backend/requirements-dev.txt`. Strict mypy and six import-linter contracts are configured. `backend/app/py.typed` is present and explicitly included in wheel package data. Host Ruff, format, mypy, import contracts, and unit/API tests pass (61 passed, one integration test deselected). A built wheel contains `app/py.typed`; Python 3.12 Docker mypy also passes.

### Step 2: Makefile — complete (2026-10-29)
- The root `Makefile` provides all 12 specified targets: `up`, `down`, `logs`, `migrate`, `test-backend`, `lint-backend`, `audit-backend`, `test-frontend`, `e2e`, `openapi`, `types`, `ci`.
- Backend and stack targets wrap Docker Compose. Frontend targets use pnpm and are runnable with the step 3 scaffold. `ci` includes backend lint, tests, and audits plus frontend lint, typecheck, format, tests, build, and audit. The GitHub Actions workflow adds Git-history secret scanning.
- `openapi` uses the `openapi-export` Compose service in the `tools` profile. It writes the public spec through a dedicated writable `/docs` mount; ordinary services keep `/docs` read-only. The admin spec does not exist yet.
- At the step 2 checkpoint, `types` failed explicitly because the generator did not yet exist. Step 3 now wires it to `openapi-typescript`. The extra `seed` target was removed because its CLI belongs to Phase 1.
- The Makefile target list and Compose configuration were checked. The OpenAPI target’s Compose command regenerated `docs/openapi/v1.json`; a second run produced identical bytes, and all five health-contract tests passed against the artifact. The initial export changed the prior file. GNU Make was unavailable on the Windows host, so the Docker command was invoked directly.

**Verification:** Git repository is initialized on branch `main` with pre-commit hooks installed; the optimized multi-stage Docker images (`naijanews-backend:dev` and `naijanews-frontend`) were built and verified running healthy in Compose.

### Step 3: Frontend scaffold (Next.js) - implemented (2026-10-29)
- Initialize Next.js app in `frontend/` with App Router, TypeScript strict, Tailwind CSS, pnpm
- Create placeholder page that calls `/api/v1/health` server-side
- Configure ESLint, Prettier, `tsconfig.json` strict
- Add `Dockerfile` for frontend
- Add Vitest + Testing Library with a basic test

The App Router shell fetches the public health endpoint on the server through `src/lib/api/client.ts`, using the checked-in types generated from `docs/openapi/v1.json`. It renders a clear available/unavailable status. The scaffold includes strict TypeScript, Tailwind, ESLint, Prettier, a pnpm lockfile, a Node 22 Dockerfile, and Vitest/Testing Library tests. Vitest was updated to 4.1.12 after the audit found critical advisories in 3.2.4. The frozen pnpm install completed. ESLint, strict TypeScript, Prettier, both Vitest cases, and a production Next.js build pass. The home route is server-rendered on demand. The OpenAPI types were generated with `openapi-typescript@7.6.1`.

### Step 4: Docker Compose updates - implemented (2026-10-29)
- Add `frontend` service
- Wire API internal URL for server-side fetches

Compose now runs the frontend dev server on localhost:3000 by default, waits for the API health check, and sets `API_INTERNAL_URL=http://api:5000` for server-side requests. The root and frontend environment examples document host development values. `make types` now runs the generator. Compose config validation and the original Node 22 image build passed. With `FRONTEND_HOST_PORT=3001` (port 3000 was occupied locally), the Compose frontend served HTTP 200 and displayed the API as Healthy through the internal URL. The container was stopped after verification. The revised Compose file gives api, migrate, worker, beat, and openapi-export one shared backend image tag. The revised frontend Dockerfile installs production dependencies only in its runtime image. A frozen production-only pnpm install and Next dev HTTP 200 smoke test passed on the host. Image rebuild verification is complete: both `naijanews-backend:dev` and `naijanews-frontend` built and all Compose services ran healthy.

### Step 5: Pre-commit hooks - implemented (2026-10-29)
- Create `.pre-commit-config.yaml`

The root pre-commit config pins Ruff 0.17.3 and Gitleaks 8.30.0 and runs ESLint on staged frontend files through a path-safe Node wrapper. The staged-file ESLint wrapper passed for two frontend files and the YAML parses. Git is initialized on branch `main` with pre-commit installed at `.git/hooks/pre-commit`; `pre-commit run --all-files` passes on all hooks (Ruff check/format, Gitleaks, ESLint).

### Step 6: GitHub Actions CI - implemented (2026-10-29)
- .github/workflows/ci.yml runs on pushes to main, pull requests, and manual dispatch.
- Backend jobs use Python 3.12 and 3.13, running Ruff, strict mypy, import-linter, pytest, pip-audit, Bandit, and an OpenAPI artifact diff.
- Frontend runs frozen pnpm install, ESLint, strict TypeScript, Prettier, Vitest, production build, pnpm audit, and a generated-types diff.
- A separate job scans Git history with pinned Gitleaks. Checkout credentials are not persisted and workflow permissions are read-only.
- The local Makefile ci aggregate now includes frontend formatting, build, and audit alongside backend checks. Git-history scanning remains in GitHub Actions.

### Step 7: Verification - implemented locally (2026-10-29)
- Backend: Ruff lint/format, strict mypy (20 files), six import contracts, Bandit, and 61 unit/API tests pass. The real PostgreSQL/Redis readiness integration test passes separately.
- Python dependency audit of the installed environment reports no known vulnerabilities; the local audit uses Windows system trust roots. The workflow audits the pinned requirement files on Linux.
- Frontend: frozen pnpm install, ESLint, TypeScript, Prettier, Vitest (2 tests), production Next.js build, and high-severity dependency audit pass after updating Vitest to 4.1.12.
- The public OpenAPI spec and generated frontend API types were regenerated and each produced identical bytes on a second run.
- Compose configuration parses. Git is initialized on branch `main`, pre-commit hooks are active, and Gitleaks scanned git history with 0 leaks found. The optimized Docker images (`naijanews-backend:dev` and `naijanews-frontend`) were built and verified running in Compose, serving the health page with HTTP 200 and displaying API status Healthy.

## Files to create/modify

### New files
- `Makefile`
- `.pre-commit-config.yaml`
- `.github/workflows/ci.yml`
- `frontend/` — entire Next.js scaffold
- Backend: import-linter config additions to `pyproject.toml`

### Modified files
- `backend/pyproject.toml` — add mypy, import-linter, bandit, pip-audit
- `backend/requirements-dev.txt` — add dev tools
- `docker-compose.yml` — step 2 adds the tools-profile OpenAPI exporter; step 4 still adds the frontend service
- `.env.example` — add frontend env vars
- `architecture.md` — update status line
- `AGENTS.md` — update status line

## Implementation choices

The architecture specifies pnpm and Node 22 LTS. The Makefile uses Docker Compose for backend commands; AGENTS.md lists direct commands for Windows hosts without GNU Make. The package lockfile pins the scaffold and testing dependencies. This workspace has no Git metadata, so the remote CI run and Git-history scan require a checkout. The host frontend install was completed for verification, then its generated node_modules, pnpm cache, and Next build cache were removed to recover space. Reinstall with pnpm install --frozen-lockfile when local frontend work resumes.
