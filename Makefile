# NaijaNews — convenience wrappers around docker compose.
#
# Windows users without GNU Make: see AGENTS.md for equivalent commands.
# Docker Compose is the primary execution interface; Make is optional.

COMPOSE := docker compose

# ── Stack lifecycle ──────────────────────────────────────────────────────────
.PHONY: up down logs migrate

up:
	$(COMPOSE) up --build -d

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f api worker beat

migrate:
	$(COMPOSE) run --rm api flask --app wsgi db upgrade

# ── Backend quality ──────────────────────────────────────────────────────────
.PHONY: test-backend test-integration lint-backend audit-backend benchmark-backend

test-backend:
	$(COMPOSE) run --rm api pytest -m "not integration"

test-integration:
	bash ./infra/scripts/test-backend.sh --require-integration -m integration

lint-backend:
	$(COMPOSE) run --rm api sh -c "ruff check . && ruff format --check . && python -m mypy app && lint-imports"

audit-backend:
	$(COMPOSE) run --rm api sh -c "pip-audit -r requirements.txt -r requirements-dev.txt && bandit -r app -q"

benchmark-backend:
	$(COMPOSE) build api
	bash ./infra/scripts/benchmark-backend.sh

# ── Frontend quality ─────────────────────────────────────────────────────────
# Frontend checks run against the pnpm workspace in frontend/.
.PHONY: lint-frontend typecheck-frontend format-frontend test-frontend build-frontend audit-frontend e2e

lint-frontend:
	pnpm --dir frontend lint

typecheck-frontend:
	pnpm --dir frontend typecheck

format-frontend:
	pnpm --dir frontend format:check

test-frontend:
	pnpm --dir frontend test

build-frontend:
	pnpm --dir frontend build

audit-frontend:
	pnpm --dir frontend audit --audit-level high

e2e:
	python3 -m unittest discover -s infra/scripts -p test_phase7_requirements.py
	bash ./infra/scripts/accept-public-frontend.sh

# Standalone disposable Stage 7.9 ingress/commit/browser proof (not dev Compose).
.PHONY: test-refresh
test-refresh:
	bash ./infra/scripts/verify-refresh-stack.sh

# ── Contract ─────────────────────────────────────────────────────────────────
.PHONY: openapi types check-contracts

# The tools-profile service has a writable docs mount only for this export.
openapi:
	$(COMPOSE) build api
	$(COMPOSE) run --rm --no-deps openapi-export

# Regenerate separate public and admin client artifacts.
types:
	pnpm --dir frontend types
	pnpm --dir frontend types:admin

check-contracts:
	bash ./infra/scripts/check-contracts.sh

# ── Local CI aggregate; Git history scan runs in GitHub Actions ─────────────
.PHONY: ci

.NOTPARALLEL: ci e2e test-refresh
ci: lint-backend test-backend test-integration audit-backend lint-frontend typecheck-frontend format-frontend test-frontend build-frontend audit-frontend check-contracts e2e
