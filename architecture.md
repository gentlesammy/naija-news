# NaijaNews Architecture

**Owner scope update (2026-11-14):** [ADR 0011](docs/adr/0011-category-icons-replace-publisher-images.md)
replaces publisher-image processing/delivery with category letter icons. The
[Milestone 6 plan](milestone6_plan.md) stages retirement of existing metadata and
delivery of a text/CSS icon component; implementation is local and tracked in
[verification](docs/phase-6-verification.md) and the [handoff](docs/phase-6-handoff.md).
Migration c650001 retires legacy image metadata after c510001. Older media-specific
diagram, target-layout, schema, removal and AWS references below describe the
superseded design, not authorization to build it. S3 backups remain a separate
deployment requirement. Phase 3–5 acceptance obligations and hosted-CI deferral remain.

Stages 4.10–4.11 add mandatory Phase 4 acceptance cases, live OpenAPI validation, an isolated 100k-article HTTP benchmark and the consumer handoff. See [current verification](docs/phase-4-verification.md), [handoff](docs/phase-4-handoff.md) and [ADR 0009](docs/adr/0009-public-api-acceptance-and-isolated-benchmarks.md). Apply new index migration **c410001** after existing **c430001**. Hosted CI is deferred by the owner; Phase 4 sign-off remains pending.

Status: **Revision 27 (2026-11-12): Phases 0–2 are complete. Phase 3 implementation through Stages 3.0–3.10 is ready for review, including mandatory integration CI, persisted quality evidence, and real cross-process refresh verification. Local results and operational contracts are in the [Phase 3 handoff](docs/phase-3-handoff.md). Phase acceptance still requires a green hosted CI run and owner sign-off; this checkout has no Git remote, so no hosted result is claimed. Stage 4.1 public schema/cursor foundations are implemented at the owner's request; Stages 4.0-4.11 are implemented locally, with final acceptance pending, including ranked coverage, accurate polling, response caching, and HTTP validators. Earlier Stage 4.2 verification passed 560 backend tests (194 integration); the current batch evidence is linked above. Hosted CI is deferred by the owner. See [Stage 4.0 evidence](docs/phase-4-stage-4.0.md). See [Stage 4.1 evidence](docs/phase-4-stage-4.1.md) and [ADR 0003](docs/adr/0003-public-contract-foundations.md). The unchanged 300-pair fixture and 0.30/0.25 thresholds remain. D18 seed activation is deferred by the owner, and refresh delivery stays disabled until the Phase 7 receiver exists. Earlier baseline/live-publisher evidence is historical.**

This document describes the target architecture and implemented foundations, core models/seeds, seven-stage ingestion, maintenance, and cache/refresh producers. The stack contains PostgreSQL, Redis, a migration service, Flask API, Celery worker, beat, and Next.js public news pages. Backend tooling, Makefile, pre-commit hooks, and CI exist. Article, discovery, story, and update read endpoints are implemented. Response caching, HTTP validators, distributed rate limits, and public CORS are implemented. The public frontend, refresh receiver and isolated acceptance tooling are implemented locally; [Phase 7 verification](docs/phase-7-verification.md) records failed and pending acceptance gates. Admin authentication/account APIs are implemented locally; the admin UI, operational APIs and production infrastructure remain planned. Publisher-image storage is retired. Milestones 1 and 2 are both part of **Phase 0**, not the later ingestion Phase 2.

## 1. Overview

**Current handoff:** [Stage 5.10](docs/phase-5-handoff.md) documents web/mobile search consumption, migration and recovery, bounded diagnostics, evidence and explicit remaining GitHub/owner actions. Documentation is delivered locally; failed performance acceptance, deferred hosted CI and pending owner sign-off prevent formal Phase 5 completion. Existing Phase 3/4 obligations remain open as recorded.

**Current local verification:** [Stage 5.9](docs/phase-5-verification.md) records 1111 passing backend tests (548 integration), final benchmark tooling checks, strict mypy on 103 app files and six kept import contracts. Measured search latency/resource failures remain acceptance blockers; hosted CI and owner sign-off remain pending.

**Earlier local verification:** [Stage 5.7](docs/phase-5-stage-5.7.md) passes 1104 backend tests (546 integration), strict mypy on 103 application files and all six import contracts. Stage 5.8 extends the mandatory Phase 3/4 acceptance gate with Phase 5 parameter variants and a separate evidence ledger; see [Stage 5.8 verification](docs/phase-5-stage-5.8.md) for execution results and hosted-CI limits. The Stage 5.7 report retains the initial failures, recheck and final full run. See the [Stages 4.10–4.11 report](docs/phase-4-verification.md) for measured performance and remaining Phase 4 acceptance work. The prior 726-test checkpoint belongs to [Stage 4.9](docs/phase-4-stage-4.9.md); earlier reports retain their historical results.

NaijaNews aggregates headlines from admin-approved Nigerian news sources (RSS/Atom first, with other source types added through adapters). It presents them NewsNow-style: fast-updating headline lists by category, tag, and story, each linking out to the original publisher. Coverage of the same event from different outlets is grouped into story clusters, so readers see who is reporting on what. We store metadata and short excerpts; category letter icons replace publisher thumbnails. We never store full article bodies. Administrators run the platform from a secured operations dashboard without code changes. They register and disable sources, inspect feed failures, change category mappings, review questionable articles, resolve duplicate clusters, and process publisher removal requests.

Guiding principles:

- **API-first.** The Flask API is the product. The Next.js site and the future React Native app are equal clients of `/api/v1`.
- **Modular monolith.** One deployable Flask backend, with Flask-Smorest Blueprints for HTTP, a service layer for business logic, and enforced import boundaries between layers (§5).
- **Ingestion is isolated.** Feed fetching runs in Celery workers, never in the request path. A broken feed cannot slow down the API.
- **Secure by default, tested by default.** Tests and security checks are part of the definition of done, not a later phase.

## 2. System context

```
                      ┌─────────────────── EC2 instance (Docker Compose) ───────────────────┐
                      │                                                                      │
 Browser ───HTTPS───► │ nginx ──/────────► Next.js (public site + /admin dashboard)          │
 Mobile app (future)  │   │                    │ server-side fetch                           │
                      │   └──/api/─────────────┴─► Flask API /api/v1  ──► PostgreSQL 16      │
                      │                            (gunicorn)         ──► Redis 7            │
                      │                                                                      │
                      │ Celery beat (singleton) ─► Redis broker ─► Celery workers            │
                      │                                              │        │              │
                      └──────────────────────────────────────────────┼────────┼──────────────┘
                                                                     │        │ upload WebP
 Publisher RSS + images ◄──────────── HTTP GET (SSRF-guarded) ───────┘        ▼
                                                                     S3 bucket (private)
 Browser ───HTTPS───► CloudFront (media.<domain>) ── origin access control ──┘
```

Target Docker Compose services: `postgres`, `redis`, `migrate` (one-shot), `api`, `worker`, `beat`, `frontend`, and `nginx` (the single public entry point in production). The first seven services exist today; nginx belongs to production deployment. In the target deployment, nginx serves the frontend and the API on **the same origin**, which keeps admin session cookies first-party and lets them be `SameSite=Strict`. Category visuals will use text/CSS letter icons (see §7a).

## 3. Technology choices

These are target choices. Current dependency installation uses pinned `requirements*.txt` files; `uv.lock` is absent. Strict mypy configuration (with documented overrides) and six import-linter contracts are present, and the GitHub Actions workflow enforces them; frontend dependencies are pinned in pnpm-lock.yaml and local checks pass.

| Concern | Choice | Notes |
|---|---|---|
| Python | 3.12 (Docker image). Planned CI also runs 3.13. | CI checks both versions. |
| Dependency management | `uv` with committed `uv.lock` | Fast, reproducible. |
| Web framework | **Flask 3** (final, ADR 0001) with **Flask-Smorest** Blueprints | OpenAPI 3 generated from schemas. Swagger UI at `/docs`, spec at `/api/v1/openapi.json`. |
| Validation / serialisation | Marshmallow (via Flask-Smorest) | One schema per request and response shape. |
| ORM / migrations | **Flask-SQLAlchemy** (SQLAlchemy 2.x, typed `Mapped[]` style) + **Flask-Migrate** (Alembic) | Uses the `db.session` scoped session. |
| DB driver | psycopg 3 (`postgresql+psycopg://`) | |
| Configuration | Environment variables, loaded from `.env` with **python-dotenv** in development | `.env` is never committed. |
| CORS | Flask-CORS, exact origins, public news/health GET/HEAD/OPTIONS only | |
| WSGI server | gunicorn | |
| Database | PostgreSQL 16 with `pg_trgm`, `unaccent` | Full-text search lives here in v1. |
| Background jobs | Celery 5 + Redis 7 | Beat runs as exactly one instance. |
| HTTP client | `httpx` | Timeouts, streaming, size limits. |
| Feed parsing | `feedparser` | Tolerant of malformed real-world feeds. |
| HTML sanitising | `nh3` | Strips summaries down to plain text. |
| Category visuals | Text/CSS letter icons | No media object storage; S3 backups remain later deployment work. |
| Admin auth | Server-side sessions in Redis, `argon2-cffi` password hashing, `pyotp` TOTP | No JWTs in the browser. |
| Rate limiting | Flask-Limiter (Redis backend) | |
| Frontend | Next.js (App Router), TypeScript strict, Tailwind CSS, pnpm, Node 22 LTS | |
| Testing | pytest, pytest-cov, respx, factory-boy; Vitest, Testing Library, Playwright | |
| Quality | ruff (lint + format), mypy (strict on `app/`), import-linter; ESLint, Prettier, `tsc --noEmit` | |
| Security scanning | pip-audit, bandit, `pnpm audit`, gitleaks, Dependabot | Runs in CI. |

## 4. Folder structure

Target layout, not a list of existing files. Foundations, core domain models/seeds, Phase 2 ingestion, and CI exist. Article/discovery services and projections now exist; remaining public/admin services, media storage, and `uv.lock` remain planned. See section 15 and the Phase 3 plan for the current file inventory.

```
naijanews/
├── AGENTS.md                       # conventions + commands for humans and AI agents
├── architecture.md                 # this document
├── README.md
├── Makefile                        # thin wrappers around docker compose commands
├── docker-compose.yml              # dev stack
├── docker-compose.prod.yml         # prod overrides (nginx, no bind mounts, no exposed DB)
├── .env.example                    # every variable documented, no real secrets
├── .github/
│   ├── workflows/ci.yml            # lint, typecheck, test, audit, build images
│   └── dependabot.yml
├── infra/
│   ├── nginx/nginx.conf            # TLS, security headers, routes /api → api, / → frontend
│   ├── postgres/init/              # CREATE EXTENSION pg_trgm, unaccent
│   ├── aws/                        # Terraform: EC2, security group, IAM role, S3, CloudFront, backups
│   └── scripts/                    # backup.sh, restore.sh, deploy.sh
├── docs/
│   ├── adr/                        # Architecture Decision Records (0001-....md)
│   └── openapi/v1.json             # generated, committed, diffed in CI
│
├── backend/
│   ├── Dockerfile                  # multi-stage, non-root user
│   ├── pyproject.toml              # deps, ruff, mypy, pytest, import-linter config
│   ├── uv.lock
│   ├── wsgi.py                     # gunicorn + `flask` CLI entry point (app = create_app())
│   ├── celery_app.py               # celery entry point (creates the Flask app, exposes `celery`)
│   ├── migrations/                 # Alembic
│   ├── seeds/
│   │   ├── publishers.yaml         # initial 10 publishers + feeds; insert-only, after that the DB
│   │   │                           #   (edited via the dashboard) is the source of truth
│   │   └── categories.yaml         # initial categories + keyword rules
│   ├── app/
│   │   ├── __init__.py             # create_app() factory: config → logging → extensions → blueprints
│   │   ├── config.py               # Settings from env (python-dotenv); fails fast on bad prod config
│   │   ├── extensions.py           # db (Flask-SQLAlchemy), migrate, api (Flask-Smorest), cors,
│   │   │                           #   redis client, celery_init_app(), app-owned limiter
│   │   ├── errors.py               # AppError + RFC 9457 problem+json handlers
│   │   ├── logging_config.py       # JSON logs, request IDs, access log
│   │   ├── cli.py                  # flask seed / feeds add|disable|fetch / articles reindex
│   │   │
│   │   ├── core/                   # cross-cutting helpers; imports no other app layer
│   │   │   ├── pagination.py       # opaque cursor encode/decode
│   │   │   ├── security.py         # SSRF guard, URL scheme validation
│   │   │   ├── cache.py            # versioned cache keys, after-commit invalidation
│   │   │   ├── revalidate.py       # signed revalidation calls to Next.js
│   │   │   └── text.py             # normalisation helpers
│   │   │
│   │   ├── models/                 # Flask-SQLAlchemy models (db.Model, typed Mapped[] columns)
│   │   │   ├── __init__.py         # imports every model so Flask-Migrate autogenerate sees them
│   │   │   ├── base.py             # timestamp mixin
│   │   │   ├── publishers.py       # Publisher, Feed, FetchRun, RejectedItem
│   │   │   ├── categories.py       # Category, CategoryMapping
│   │   │   ├── tags.py             # Tag, TagAlias
│   │   │   ├── articles.py         # Article, ArticleCategory, ArticleTag, ArticleFlag
│   │   │   ├── stories.py          # StoryCluster, ClusterDecision
│   │   │   ├── media.py            # Image
│   │   │   ├── accounts.py         # AdminUser, AdminInvite, AdminRecoveryCode
│   │   │   ├── audit.py            # AuditLog (append-only)
│   │   │   ├── reviews.py          # ReviewItem
│   │   │   ├── removals.py         # RemovalRequest, DomainBlocklist
│   │   │   └── jobs.py             # AdminJob
│   │   │
│   │   ├── schemas/                # marshmallow schemas: request validation + response shapes
│   │   │   ├── common.py           # envelope, pagination, problem+json error schema
│   │   │   ├── health.py
│   │   │   └── …                   # one module per API resource (articles, stories, admin/…)
│   │   │
│   │   ├── services/               # business logic; owns queries and transaction boundaries
│   │   │   ├── health.py           # DB / Redis readiness checks
│   │   │   ├── publishers.py       # create, disable, due_feeds, record_fetch_result
│   │   │   ├── categories.py       # mappings, keyword rules, impact preview
│   │   │   ├── tags.py             # alias matching, dictionary management
│   │   │   ├── articles.py         # find_existing, save, list, visibility
│   │   │   ├── dedup.py            # the three dedup levels (§8)
│   │   │   ├── clustering.py       # candidate scoring + assignment (§8a)
│   │   │   ├── stories.py          # top stories, merge, split
│   │   │   ├── search.py           # FTS queries (§9)
│   │   │   ├── media.py            # image processing (§7a)
│   │   │   ├── storage.py          # S3 / local storage backends; the only S3 caller
│   │   │   ├── accounts.py         # auth, TOTP, step-up, sessions, invites, permissions
│   │   │   ├── audit.py            # record()
│   │   │   ├── reviews.py          # raise_item, resolve, dismiss
│   │   │   ├── removals.py         # verify, decide, execute
│   │   │   ├── jobs.py             # admin job lifecycle
│   │   │   ├── dashboard.py        # KPI aggregates
│   │   │   └── notifications.py    # security emails (SES; console backend in dev)
│   │   │
│   │   ├── ingestion/              # the 7-stage pipeline (§7); calls services, never api/ or tasks/
│   │   │   ├── sources/            # one adapter per source type, common interface
│   │   │   │   ├── base.py         # SourceAdapter protocol: fetch() → RawEntry list
│   │   │   │   ├── rss.py          # RSS 2.0 / Atom via feedparser
│   │   │   │   └── news_sitemap.py # Google News sitemap XML (defusedxml)
│   │   │   ├── fetcher.py          # safe HTTP fetch, conditional GET (shared by adapters)
│   │   │   ├── normalizer.py       # canonical URL, plain text, dates, image pick, hashes
│   │   │   ├── validator.py        # field rules + publisher domain allowlist
│   │   │   ├── classifier.py       # categories + tags
│   │   │   ├── pipeline.py         # orchestrates the 7 stages for one source
│   │   │   ├── retention.py        # 180-day article + image pruning
│   │   │   └── scheduler.py        # which feeds are due, backoff maths
│   │   │
│   │   ├── tasks/                  # Celery tasks: thin wrappers that call ingestion/ or services/
│   │   │   ├── health.py           # ping (worker smoke test)
│   │   │   ├── ingestion.py        # schedule_due_feeds, fetch_feed
│   │   │   ├── media.py            # process_image
│   │   │   ├── maintenance.py      # retention, auto-dismiss stale reviews
│   │   │   ├── revalidate.py       # debounced Next.js revalidation
│   │   │   └── admin_jobs.py       # reclassify, bulk hide, removal execution
│   │   │
│   │   └── api/
│   │       └── v1/                 # Flask-Smorest Blueprints, all mounted under /api/v1
│   │           ├── __init__.py     # register_blueprints(api)
│   │           ├── articles.py     # thin routes: parse → service → serialise
│   │           ├── categories.py
│   │           ├── tags.py
│   │           ├── stories.py
│   │           ├── publishers.py
│   │           ├── search.py
│   │           ├── updates.py      # lightweight "new headlines since" polling
│   │           ├── health.py
│   │           └── admin/          # /api/v1/admin/*: every route requires an admin session
│   │               ├── __init__.py # blueprint; default-deny permission check at registration
│   │               ├── auth.py     # login, TOTP, step-up, logout, me, sessions, recovery codes
│   │               ├── users.py    # invites, roles, deactivate, 2FA reset (owner + step-up)
│   │               ├── dashboard.py
│   │               ├── reviews.py  # queue, resolve, dismiss, bulk
│   │               ├── mappings.py # category mappings, unmapped labels, keyword rules
│   │               ├── removals.py # removal requests + blocklist
│   │               ├── jobs.py     # job status / progress
│   │               ├── publishers.py
│   │               ├── feeds.py    # sources: CRUD, test dry run, approve/reject
│   │               ├── categories.py
│   │               ├── tags.py     # tag dictionary + aliases
│   │               ├── stories.py  # merge / split clusters
│   │               ├── articles.py # hide/unhide (takedown requests)
│   │               └── audit.py
│   │
│   └── tests/
│       ├── conftest.py             # app, db (transaction-per-test), client fixtures
│       ├── factories.py
│       ├── fixtures/feeds/         # recorded real RSS/Atom samples + malicious samples
│       ├── unit/                   # pure functions + app factory, no DB
│       ├── integration/            # services, pipeline against Postgres
│       └── api/                    # HTTP-level tests, validated against OpenAPI schema
│
└── frontend/
    ├── Dockerfile                  # multi-stage, `output: standalone`, non-root
    ├── package.json
    ├── pnpm-lock.yaml
    ├── next.config.ts              # security headers, image domains
    ├── tailwind.config.ts
    ├── tsconfig.json               # strict
    ├── src/
    │   ├── app/
    │   │   ├── layout.tsx
    │   │   ├── page.tsx            # top stories
    │   │   ├── [category]/page.tsx
    │   │   ├── stories/[id]/page.tsx   # every outlet's coverage of one story
    │   │   ├── tags/[slug]/page.tsx
    │   │   ├── publishers/[slug]/page.tsx
    │   │   ├── internal/revalidate/route.ts  # signed webhook from backend; blocked at nginx
    │   │   ├── search/page.tsx
    │   │   ├── admin/
    │   │   │   ├── login/page.tsx
    │   │   │   ├── layout.tsx      # session check → redirect to login (UX only; API enforces)
    │   │   │   ├── page.tsx        # overview: KPI cards, failing feeds, lag, queues, recent actions
    │   │   │   ├── publishers/     # list, new, [slug]/edit
    │   │   │   ├── feeds/          # list, new (with test-fetch preview), [id] health + failures
    │   │   │   ├── reviews/        # unified review queue, filter by type
    │   │   │   ├── removals/       # removal requests: log, verify, execute
    │   │   │   ├── mappings/       # category mappings, unmapped labels, keyword rules
    │   │   │   ├── users/          # admins, invites, roles (owner only)
    │   │   │   ├── account/        # own password, 2FA, recovery codes, sessions
    │   │   │   ├── invite/[token]/ # accept invite, set password, enrol TOTP
    │   │   │   ├── categories/
    │   │   │   ├── tags/
    │   │   │   ├── stories/        # cluster review: merge, split
    │   │   │   ├── articles/       # search + hide
    │   │   │   └── audit/page.tsx
    │   │   ├── not-found.tsx
    │   │   └── error.tsx
    │   ├── middleware.ts           # /admin: CSP nonce, noindex, no-store
    │   ├── components/             # HeadlineList, HeadlineItem, CategoryNav, SearchBox
    │   ├── components/admin/       # StatCard, DataTable, forms, ConfirmByName dialog,
    │   │                           #   StepUpPrompt, ImpactPreview, Can (UI hint only)
    │   ├── lib/api/
    │   │   ├── schema.d.ts         # generated from docs/openapi/v1.json
    │   │   └── client.ts           # typed fetch wrapper (openapi-fetch)
    │   └── lib/format.ts           # relative time, WAT display
    └── tests/
        ├── unit/                   # Vitest + Testing Library
        └── e2e/                    # Playwright against the compose stack
```

## 5. Backend layering and module boundaries

The backend is a **modular monolith organised by layer**: one Flask app, one database, one deployable unit, with Flask-Smorest Blueprints for HTTP and a service layer for business logic. Domains (publishers, articles, stories, …) are the files within each layer, named the same way across layers (`models/articles.py`, `schemas/articles.py`, `services/articles.py`, `api/v1/articles.py`).

```
HTTP request
   │
   ▼
api/v1/<resource>.py      Flask-Smorest Blueprint. Parses and validates with a schema,
   │                      calls ONE service function, returns the result. No queries, no rules.
   ▼
services/<domain>.py      Business rules, queries (Flask-SQLAlchemy session), transaction
   │                      boundaries, raises AppError subclasses. Plain functions, easy to test.
   ▼
models/<domain>.py        db.Model tables and relationships. No business logic.

tasks/<area>.py           Celery tasks. Thin: deserialise args, call ingestion/ or services/.
ingestion/                The 7-stage pipeline. Calls services/. Never touches HTTP or Celery.
schemas/                  Marshmallow schemas, shared by api/ (and by tasks/ for payloads).
core/                     Cross-cutting helpers (pagination, SSRF guard, cache, text).
```

Import rules (six local `import-linter` contracts are configured in `backend/pyproject.toml`; the workflow enforces them in Milestone 2 step 6):

1. `api/` may import `services/`, `schemas/`, `errors`, and `extensions`. **Never `models/`** directly, and never `ingestion/` or `tasks/`.
2. `services/` may import `models/`, `core/`, `errors`, `extensions`, and other services. Never `api/` or `tasks/`.
3. `ingestion/` may import `services/` and `core/`. Never `api/` or `tasks/`.
4. `tasks/` may import `ingestion/` and `services/`. It contains no logic: a task that's more than "load args → call function → log" is a smell.
5. `models/` imports only `extensions` (for `db`) and other models.
6. `core/` imports nothing from the other layers.
7. Services own transaction boundaries (`db.session.commit()`). Route handlers never commit. Tasks commit only by calling a service.
8. A separate "repository" layer is **not** used. Flask-SQLAlchemy queries live in services. Splitting them out would be an unnecessary abstraction at this size. Revisit only if a service grows complex query-building.

Every layer is reached through Flask's app context (`db`, `current_app`), so the same service code runs in API requests, Celery tasks, and CLI commands. Celery tasks run inside an app context through a `FlaskTask` base class (see `extensions.py`).

Domains:

| Domain | Owns | Public service operations (examples) |
|---|---|---|
| `publishers` | `publishers`, `feeds` | `list_publishers`, `get_by_slug`, `due_feeds`, `record_fetch_result` |
| `categories` | `categories`, `category_mappings` | `list_categories`, `get_by_slug`, `resolve_labels(feed, labels)`, `keyword_rules`, `unmapped_labels`, `impact_preview(change)` |
| `tags` | `tags`, `tag_aliases` | `match(text) → tags`, `list_tags`, `get_by_slug` |
| `articles` | `articles`, `article_categories`, `article_tags` | `find_existing(candidate)`, `save(candidate)`, `list_articles(filters, cursor)`, `get_article` |
| `stories` | `story_clusters` | `assign(article)`, `list_top_stories`, `get_story`, `merge`, `split` |
| `search` | queries over `articles` | `search(query, filters, cursor)` |
| `media` | `images` | `register_source(url)`, `process(image_id)`, `public_url(image, width)`, `delete_for_articles(ids)` |
| `accounts` | `admin_users`, `admin_invites`, `admin_recovery_codes` | `authenticate`, `verify_totp`, `step_up`, `create_session`, `revoke_sessions`, `invite`, `requires(permission)` |
| `reviews` | `review_items`, `article_flags`, `cluster_decisions` | `raise_item` (idempotent), `list_queue`, `resolve`, `dismiss` |
| `removals` | `removal_requests`, `domain_blocklist` | `log_request`, `verify`, `decide`, `execute` (job), `is_blocked(domain)` |
| `admin_jobs` | `admin_jobs` | `start(type, params)`, `progress`, `result`. Bounded, resumable background jobs. |
| `dashboard` | (reads only) | `stats()`, cached 60 s |
| `audit` | `audit_log` | `record(actor, action, entity, before, after)` |
| `ingestion` | `fetch_runs`, `rejected_items` | `fetch_feed(feed_id)`, `schedule_due_feeds()`, `test_feed(url, type)`, `prune_expired()` |

Cache invalidation is cross-cutting, so it lives in `core/cache.py`. Services call `cache.invalidate_after_commit(scopes)`, which registers a SQLAlchemy `after_commit` hook. Invalidation therefore only fires for data that was actually committed, never for a rolled-back transaction.

Admin write operations go through the same services as ingestion (for example `services.publishers.create_publisher`). Each admin write calls `audit.record` inside the same transaction, so a change can never happen without its audit row.

## 6. Data model

All timestamps are `timestamptz`, stored in UTC. The UI displays West Africa Time (WAT, UTC+1). Primary keys are `bigint` identities. Public URLs use slugs, not IDs.

**publishers**: `id`, `slug` (unique), `name`, `website_url`, `logo_url`, `allowed_domains` (text[], e.g. `{punchng.com}`; article links must point to one of these domains, see §7 stage 3), `country` (default `NG`), `is_active`, `created_at`, `updated_at`.

**feeds** (any approved source; "feed" is used throughout for brevity): `id`, `publisher_id` (FK), `source_type` (`rss`, `news_sitemap`; extensible), `url` (unique), `approval_status` (`pending`, `approved`, `rejected`), `approved_by` (FK → admin_users, nullable), `approved_at`, `default_category_id` (FK, nullable), `is_active`, `fetch_interval_seconds` (default 600), `etag`, `last_modified`, `last_fetched_at`, `next_fetch_at` (indexed), `consecutive_failures`, `last_error`. The scheduler only picks feeds where `approval_status = 'approved' AND is_active`. Launch seeds are inserted as approved.

**categories**: `id`, `slug` (unique), `name`, `sort_order`, `keywords` (text[] for rule-based tagging).

**tags**: `id`, `slug` (unique), `name`, `kind` (`person`, `place`, `organisation`, `topic`), `is_active`. Tags are fine-grained and many per article (e.g. "Tinubu", "CBN", "Lagos", "Fuel subsidy"). Categories are coarse, with 1–2 per article.

**tag_aliases**: `tag_id`, `alias` (unique, normalised lowercase + unaccented). Examples: "Bola Tinubu", "President Tinubu", "Asiwaju" → Tinubu. "Central Bank of Nigeria", "CBN" → CBN.

**article_tags**: (`article_id`, `tag_id`) PK, `source` (`alias_match`, `feed_category`, `manual`).

**story_clusters**: `id`, `lead_article_id` (FK, the headline shown for the story), `first_seen_at`, `last_updated_at` (indexed), `article_count`, `publisher_count`, `primary_category_id`, `score` (indexed, see §8a), `is_locked` (an admin edit stops automatic changes).

**rejected_items**: `id`, `feed_id`, `fetch_run_id`, `reason` (e.g. `title_missing`, `domain_not_allowed`, `url_invalid`), `raw_url`, `raw_title` (truncated), `created_at`. Retained for 30 days. This is what the dashboard shows as "why items from this source are being dropped".

**articles**:

| Column | Notes |
|---|---|
| `id` | bigint identity |
| `publisher_id`, `feed_id` | FKs. Attribution is mandatory. |
| `guid` | Feed-provided ID, nullable. Unique together with `feed_id`. |
| `url` | Original link as published |
| `canonical_url` | Normalised URL |
| `url_hash` | SHA-256 of `canonical_url`, **unique** |
| `content_hash` | SHA-256 of publisher + normalised title, indexed |
| `title` | Plain text, max 500 chars |
| `summary` | Plain text, max 1000 chars, HTML stripped |
| `image_id` | FK → `images`, nullable. The API exposes only our CDN URL, never the publisher's. |
| `visibility` | `visible`, `held` (awaiting review), `hidden` (admin or removal request). Only `visible` is ever returned by public endpoints. Plus `hidden_reason`. |
| `duplicate_of_id` | FK → `articles`, nullable. Set when an admin marks an article as a duplicate. |
| `author` | Nullable |
| `published_at` | From feed. Clamped (see §7). Indexed DESC together with `id`. |
| `fetched_at` | When we first saw it |
| `search_vector` | Generated `tsvector`, GIN index |
| `story_cluster_id` | FK → `story_clusters`, NOT NULL. A story with only one outlet is a cluster of one. |
| `title_normalised` | Lowercase, unaccented, punctuation stripped. Has a trigram GIN index used for clustering. |

**article_categories**: (`article_id`, `category_id`) PK, `source` enum (`feed`, `keyword`, `manual`).

**fetch_runs**: `id`, `feed_id`, `started_at`, `finished_at`, `status` (`ok`, `not_modified`, `error`), `http_status`, `items_seen`, `items_new`, `error`. Retained for 30 days.

**Retired image metadata:** migration c650001 removes `images` and `articles.image_id`. No replacement asset table is needed; existing category fields drive letter icons.

**admin_users**: `id`, `email` (unique, citext), `role` (`viewer`, `editor`, `owner`), `password_hash` (argon2id), `totp_secret_enc` (AES-GCM), `totp_last_step` (replay protection), `is_active`, `last_login_at`, `last_login_country`, `failed_attempts`, `locked_until`, `created_by`, `created_at`.

**audit_log**: `id`, `admin_user_id`, `action` (e.g. `feed.create`, `publisher.disable`, `article.hide`), `entity_type`, `entity_id`, `before` (jsonb), `after` (jsonb), `ip`, `created_at`. Append-only. Never pruned by retention.

Retention also deletes story clusters that have no articles left.

Publishers and feeds are never hard-deleted from the dashboard. "Remove" sets `is_active = false`, which stops fetching and hides the publisher's articles from public endpoints, while keeping attribution and audit history intact. Retention purges the publisher's articles after 180 days. Hard delete is a CLI-only operation and requires confirmation.

## 7. Ingestion pipeline

The pipeline has seven stages, run in order for each approved source. Each stage is a plain, separately tested function in `ingestion/`. `pipeline.py` only wires them together. Celery tasks only call `pipeline.py`.

```
beat (every 60s) ─► schedule_due_feeds ─► fetch_feed(feed_id) × N        [queue: ingestion]
   (approved + active + due only; Redis lock per feed so a slow one is never fetched twice)

 1. Fetch RSS or approved source
      adapter = sources[feed.source_type]          rss | news_sitemap | (future adapters)
      SSRF guard → httpx GET (connect 5s, read 15s, max 5 MB, max 3 redirects, each re-validated)
      conditional GET (ETag / Last-Modified); 304 → record not_modified, stop
 2. Parse headline, URL and metadata
      adapter.parse(bytes) → RawEntry{title, link, guid, summary, published, author,
                                      feed_categories, image_candidates}
      malformed ("bozo") feeds are logged and parsed where possible
 3. Normalise URL and validate fields
      canonical URL, plain-text title/summary (nh3), date clamping, image candidate pick
      validation rules (below); hard failures → rejected_items with reason, entry dropped
      soft problems → flags (spam/sponsored/date suspect) for the review queue (§7b, workflow 4)
 4. Check for existing article
      dedup levels 1–3 (§8): (feed_id, guid) → url_hash → content_hash
      GUID/content match → skip; URL match → classify and persist additive metadata
 5. Categorise and tag
      categories: feed default + feed <category> elements mapped by slug + keyword rules
      tags:       alias dictionary match on title + summary (§7d)
 ┌─ one DB transaction per entry ─────────────────────────────────────────────────────────┐
 6. Save article and update story cluster
      INSERT … ON CONFLICT (url_hash) DO NOTHING      (concurrent-safe)
      visibility = held if any hold-flag, else visible; write article_flags + review_items
      stories.assign(article) → join a matching cluster or create a new one (§8a)
                                 grey-zone score → cluster_suggestion review item
      recompute cluster counts, lead article and score; no image registration
 └────────────────────────────────────────────────────────────────────────────────────────┘
 7. Invalidate cache and refresh feeds          (after commit, never before)
      bump cache versions: global, category:*, tag:*, publisher:*, story:*  (§10a)
      no media tasks; Phase 6 retires legacy image metadata
      enqueue debounced Next.js revalidation for affected paths             [queue: celery]

 finally: write fetch_runs row; update etag, next_fetch_at, consecutive_failures
```

**Failure isolation:** a bad entry is rejected in stage 3 or rolled back in stage 6 without affecting the other entries in the same fetch. A failure in stage 1 or 2 fails the whole run and triggers backoff. Stage 7 is best-effort: if Redis or Next.js is down, cached data simply expires on its normal TTL (60 s), so stale data is bounded.

**Stage 3.8 runtime:** the pipeline calls all seven boundaries, with Stage 7's registrar passed into the save service so its intent is captured before commit. Stage 4 is read-only; level-1 GUID and level-3 content skips stop there, while URL duplicates proceed through Stage 5 and additive persistence. New category/tag links preserve manual provenance, recompute story metadata, and register refresh only when links change. Named uniqueness-race recovery follows the same policy. Phase 6 removes pending-image metadata and registration.

Fetch-run/feed-state/rejection writes now belong to `services.publishers`. Entry errors roll back and increment `PipelineResult.items_failed`, with feed/run/index/stage/exception-class diagnostics; other entries continue. Partial runs record error/backoff and retain old validators for retry. Parse failures share the 20-failure auto-disable policy. Auto-disable acquires the story lock before feed row locks, repairs affected public stories, and registers refresh. Redis/dispatcher errors after commit remain best-effort. See [Stage 3.8 contracts](docs/phase-3-stage-3.8.md).

ADR 0011 cancels image processing. Articles use category letter icons without waiting for media; Phase 6 retires the currently unused image metadata path.

**Source types (adapters):** v1 ships `rss` (RSS 2.0 and Atom) and `news_sitemap` (Google News sitemap XML, which many Nigerian WordPress sites publish even when their RSS feeds are broken). Every adapter implements the same `SourceAdapter` protocol and returns `RawEntry` objects. Stages 3–7 never know which adapter ran. A new adapter (e.g. a publisher's JSON API) needs an ADR and fixture tests. HTML scraping is not an approved source type.

**Approval flow:** a source added in the dashboard is `pending` until an editor runs a test fetch and approves it (§7b, workflow 1). Sources on a blocklisted domain can't be created, and the fetcher re-checks `domain_blocklist` before every fetch. Only approved sources are scheduled. Rejected sources are kept so the same URL isn't re-proposed without notice.

**Validation rules (stage 3):**

| Field | Rule | Rejection reason |
|---|---|---|
| title | Required after stripping HTML; 10–500 characters; not all-caps spam patterns | `title_missing`, `title_length` |
| link | Required; http(s); passes canonicalisation | `url_invalid` |
| link host | Must match the publisher's `allowed_domains` (subdomains allowed) | `domain_not_allowed` |
| published_at | Parseable, otherwise falls back to fetch time. Older than 7 days → reject (stale backfill). | `too_old` |
| summary | Optional; truncated to 1000 characters on a word boundary | (never rejected) |
| image | Optional; http(s) only; otherwise dropped silently | (never rejected) |

The domain allowlist matters for security and trust: a compromised or misconfigured feed cannot push links to arbitrary sites under a trusted publisher's name.

Normalisation details:

- **Canonical URL:** lowercase scheme and host, strip `www.`, strip fragment, drop tracking params (`utm_*`, `fbclid`, `gclid`, `amp`, `ref`), sort remaining query params, strip trailing `/amp/` and the trailing slash.
- **Dates:** if `published_at` is missing, use `fetched_at`. If it is more than 10 minutes in the future, clamp to `fetched_at`. If the feed has no timezone, assume WAT, because Nigerian WordPress feeds often omit it.
- **Category icons:** adapters ignore image metadata; public category fields drive the client-rendered letters.
- **Backoff:** on failure, `next_fetch_at = now + interval × 2^failures`, capped at 6 hours. After 20 consecutive failures the feed is auto-disabled and an error is logged.
- **Politeness:** an identifying User-Agent (`NaijaNewsBot/1.0 (+contact URL)`), a minimum 5-minute interval per feed, and respect for `robots.txt` (cached daily).

## 7a. Category letter icons

ADR 0011 supersedes the former image proxy. The owner selected the first two letters
of the category name as the visual: Politics displays PO, Business BU. The client
renders text in a fixed-size CSS icon; no publisher image is fetched or processed,
and no icon image file is generated or stored. See the Milestone 6 plan for stages.

Use the first category in an article's public ordered categories list; category
views use their category and stories prefer their public primary category, then the
lead article's first category. Missing/insufficient names use NN. The ADR specifies
Unicode handling, stable slug colors and accessible labels. Web and mobile share
the same contract and examples, using existing API category fields.

Keep the public v1 image property null for compatibility. Phase 6 removes unused
image candidate registration, image-based automatic lead preferences and legacy
image schema through c650001 after c510001. Existing live metadata remains until
operators apply the migration; downgrade cannot restore deleted metadata.

S3/CloudFront media, MinIO and image processing tasks are canceled Phase 6 work.
The separate deployment backup requirement is unaffected. News-page integration
and the signed frontend revalidation receiver remain Phase 7.

## 7b. Admin dashboard (operations)

**Principle:** anything an operator routinely changes is data in the database, editable in the dashboard, and never needs a code change or deploy. That covers sources, publishers, category mappings, keyword rules, tags, review decisions, cluster corrections, and removal requests. One deliberate exception: clustering thresholds stay in code config, because changing them must pass the labelled precision/recall test (§8a).

### Overview page

| Card | Definition | Drill-down |
|---|---|---|
| **Active publishers** | Publishers with `is_active` and at least one approved, active source | Sources page, filtered |
| **Articles indexed** | Visible articles within the 180-day window, with a +N last-24 h delta | Article search |
| **Feed success rate** | `(ok + not_modified) / all fetch_runs` over the last 24 h, plus a sparkline. Below 95% turns amber, below 85% red. | Feed health, sorted worst first |
| **Pending reviews** | Open `review_items`, split by type, with the oldest item's age | Review queue |

Below the cards: the top 5 failing feeds, ingestion lag (time since the last new article; amber after 15 min), Celery queue depths, open removal requests with their deadline, and the last 10 admin actions. All figures come from `GET /api/v1/admin/dashboard/stats`. They are computed by indexed aggregate queries and cached in Redis for 60 s, so loading the dashboard never scans the articles table.

### Workflows

**1. Register and disable sources**
- Create a publisher (name, website, `allowed_domains`, logo). A domain on the `domain_blocklist` (publishers who opted out, see workflow 6) cannot be added.
- Add a source: type (`rss` or `news_sitemap`), URL, default category, fetch interval. A **test preview** (stages 1–5 as a dry run, nothing persisted) is mandatory. The dashboard shows parsed items, rejected items with reasons, proposed categories and tags, and any unmapped feed labels.
- The source is submitted as `pending`, which creates a `source_approval` review item. Approval requires the `editor` role and a test preview run in the last 15 minutes.
- Disabling takes effect immediately and requires a reason. Editing a source URL sends it back to `pending`, because a new URL is effectively a new source.

**2. Inspect feed failures**
- The feed health table is sortable by 24 h success rate, consecutive failures, last success, average duration, and rejection rate.
- The feed detail page shows:
  - A timeline of `fetch_runs`: status, HTTP code, duration, and items seen, new, and rejected.
  - The last error, categorised (`dns`, `timeout`, `tls`, `http_4xx`, `http_5xx`, `parse_error`, `ssrf_blocked`, `too_large`).
  - Rejected items grouped by reason, with samples.
- Actions: retry now, pause or resume, change interval, and open the test preview against the live URL.
- A feed that auto-disables after 20 failures raises a `feed_auto_disabled` review item, so it cannot disappear silently.

**3. Change category mappings**
- `category_mappings` maps a feed's own labels (e.g. Punch's `<category>Metro Plus</category>`) to our categories. Scope precedence: feed, then publisher, then global.
- **Unmapped labels** view: every label seen in the last 30 days that has no mapping, with its frequency and sample headlines, sorted by count. One click maps a label to a category or marks it ignored.
- Editing keyword rules: plain words and phrases only, never regex (prevents ReDoS). Each word belongs to a category.
- **Impact preview** before saving: "this change would re-categorise N articles from the last 7 days". After saving, the admin can run an optional **reclassify** background job (bounded to 7 days, progress shown, audited). Manually set categories are never overwritten.

**4. Review questionable articles**
- Stages 3, 5, and 6 raise **flags** for soft problems instead of rejecting the article outright:

| Flag | Raised when | Default |
|---|---|---|
| `uncategorised` | Only fell back to Top Stories | publish + review |
| `sponsored_suspect` | Title or summary has markers such as "sponsored", "advertorial", "press release", "promoted" | **hold** |
| `spam_suspect` | All-caps title, excessive punctuation or emoji, banned phrases | **hold** |
| `date_suspect` | `published_at` clamped or missing | publish + review |
| `near_duplicate` | Same-publisher content similarity just below the dedup threshold | publish + review |
| `probation_source` | Source approved in the last 7 days | publish + review (sampled 1 in 5) |

- `articles.visibility` is `visible`, `held`, or `hidden`. Held articles are not shown publicly until approved.
- Actions: approve, hide (reason required), edit categories and tags, mark "duplicate of …" (hides it and records the canonical article), dismiss the flag.
- Bulk actions are capped at 500 items and run as background jobs.

**5. Resolve duplicate clusters**
- **Cluster suggestions:** stage 6 raises a `cluster_suggestion` review item when a clustering score lands in the grey zone (currently 0.25 <= score < 0.30, just below the join threshold). The admin sees both stories side by side and can **merge** them or confirm they are **distinct**. Stage 3.4 returns suggestions only; persistence follows in Stage 3.5.
- A "distinct" decision is stored in `cluster_decisions`, so the same pair is never suggested again.
- Large-cluster check: a cluster that reaches more than 15 articles, or spans more than 48 h, raises a review item, because it may have absorbed an unrelated story.
- Story page actions: merge, split selected articles out, change the lead article, lock or unlock. Every edit locks the cluster (§8a).

**6. Process publisher removal requests**
- **Intake (v1):** an admin logs requests received by email or letter. A public intake form is an open decision (D19).
- Scope options: specific article URLs, images only, or a full publisher opt-out.
- **Verification:** the request must come from an email address on one of the publisher's `allowed_domains`, or from a contact confirmed through the publisher's website. The verifier records the method and evidence. This stops someone impersonating a rival publisher to get their coverage removed.
- **States:** `received → verifying → approved | rejected → executing → completed`. `due_at` defaults to 72 h from receipt and is highlighted on the dashboard when close.
- **Execution** requires the `owner` role, step-up re-authentication, and typing the publisher's name. It runs as an idempotent background job:
  1. Hide the matching articles.
  2. Purge their images from S3 and invalidate the CloudFront paths.
  3. For a full opt-out: disable all sources and add the publisher's domains to `domain_blocklist`.
  4. Bump the cache scopes.
- Hidden rows are hard-deleted after a 7-day grace period (to undo mistakes). The request record and audit trail are kept permanently as evidence of compliance.

### Data model additions

- **review_items**: `id`, `type` (`source_approval`, `feed_auto_disabled`, `article_flag`, `cluster_suggestion`, `large_cluster`, `unmapped_category`, `removal_request`), `entity_type`, `entity_id`, `reason`, `details` (jsonb), `priority`, `status` (`open`, `resolved`, `dismissed`), `assigned_to`, `resolved_by`, `resolution`, `created_at`, `resolved_at`. A partial unique index on (`type`, `entity_type`, `entity_id`) WHERE `status = 'open'` means no duplicate open items. Low-priority items auto-dismiss after 14 days, with an audit entry.
- **article_flags**: `article_id`, `flag`, `details`, `created_at`.
- **category_mappings**: `id`, `scope` (`global`, `publisher`, `feed`), `scope_id`, `source_label_normalised`, `category_id` (nullable when `is_ignored`), `is_ignored`, `created_by`. Unique on (`scope`, `scope_id`, `source_label_normalised`).
- **cluster_decisions**: `cluster_a_id`, `cluster_b_id`, `decision` (`distinct`), `decided_by`, `created_at`.
- **removal_requests**: `id`, `publisher_id`, `requester_name`, `requester_email`, `scope` (`articles`, `images`, `publisher`), `article_urls` (text[]), `verification_method`, `verification_notes`, `status`, `received_at`, `due_at`, `decided_by`, `decision_reason`, `executed_at`, `execution_summary` (jsonb).
- **domain_blocklist**: `domain` (unique), `reason`, `removal_request_id`, `created_by`, `created_at`.
- **admin_jobs**: `id`, `type` (`reclassify`, `bulk_hide`, `removal_execute`), `params`, `status`, `progress`, `started_by`, `result`, `created_at`, `finished_at`.
- **articles**: `visibility` and `duplicate_of_id` (see §6).
- **admin_invites**: `id`, `email`, `role`, `token_hash`, `invited_by`, `expires_at`, `used_at`.
- **admin_recovery_codes**: `admin_user_id`, `code_hash`, `used_at`.

## 7c. Admin security

**Stages 8a.12–8a.13:** The [acceptance ledger](docs/phase-8a-verification.md),
[ASVS review](docs/security/phase-8a-asvs.md), and
[operator handoff](docs/phase-8a-handoff.md) cover independent route and journey
inventories, the current outcomes, and rollout and recovery. Restricted login
and enrolment challenge creation and cancellation write redacted primary audit
events in the owning SQL transaction. The phase release ledger tracks the
independent review, deployment, hosted CI and owner decisions.

**Stage 8a.11:** [Report](docs/phase-8a-stage-8a.11.md) and
[ADR 0025](docs/adr/0025-isolated-https-admin-acceptance.md) describe the
isolated nginx TLS lab, real Chromium and Flask account journeys, and
dependency fault injection. The fixture uses the repository's runtime audit
grants and shared PostgreSQL/Redis behind two independent API processes.

**Stages 8a.9–8a.10:** [Report](docs/phase-8a-stages-8a.9-8a.10.md) and
[ADR 0024](docs/adr/0024-admin-interface-and-browser-authority.md) record the
dynamic admin layout and strict per-response CSP. The browser uses fixed,
typed same-origin admin operations and keeps CSRF and one-time proofs in memory.
Each protected view waits for Flask identity. Owner changes require a target
confirmation, a fresh permission and step-up check, and a re-read of the selected
record. The public shell and route URLs remain separate from admin rendering.

**Stage 8a.8:** [Report](docs/phase-8a-stage-8a.8.md) and
[ADR 0023](docs/adr/0023-admin-notification-delivery.md) record committed-only
security mail, recipient snapshots, encrypted private invitations, retries and
offline country baselines. Migration **c880001 follows c860001**. The development
console emits redacted summaries and production SES is opt-in with the EC2 role.
The admin sign-in path uses a checksum-pinned local MMDB and the existing trusted
peer policy. The real ingress, browser enrolment, live SES and Phase 8b producers
remain separate work.

**Stages 8a.6–8a.7 (2026-11-22):** [Report](docs/phase-8a-stages-8a.6-8a.7.md) and
[ADR 0022](docs/adr/0022-admin-authentication-and-account-lifecycle.md) deliver
CLI bootstrap, password/TOTP login, step-up, restricted enrolment/recovery and
owner-protected account/invite/session APIs. Migration **c860001 after c810001**
isolates encrypted pending factors from confirmed credentials. Every sensitive
write rechecks authority under management lock 801001; last-owner invariants include
routine resets and emergency CLI replacement. Development is unchanged. Separate
admin contracts are regenerated; dispatch, UI, HTTPS and formal security/hosted/
owner acceptance remain later gates. Earlier dated checkpoints retain their scope.

**Stages 8a.4–8a.5 (2026-11-17):** [Report](docs/phase-8a-stages-8a.4-8a.5.md) and
[ADR 0021](docs/adr/0021-bounded-admin-sessions-and-request-guards.md) record bounded
Redis session/pre-auth state, pending/install/activate SQL authority, durable
revocation, permission/CSRF/method guards and distributed limits/lockout. Sensitive
writes recheck under the common management/account lock order. The single API
extension produces independent public/admin specs and generated response rules.
Only the CSRF bootstrap is exposed by default; an empty ADMIN_ORIGIN fails admin
requests closed and runtime admin docs remain disabled. Full login/account journeys,
real HTTPS ingress and final security/hosted/owner review remain later stages.

**Stages 8a.1–8a.3 (2026-11-17):** [Implementation report](docs/phase-8a-stages-8a.1-8a.3.md)
records account/challenge/session-registry storage, immutable audit and mutable
notification intents in migration c810001 after c650001. Model-free credential
primitives and transaction-composable services supply replay-safe proof consumption
and atomic audit; bounded lease claims recover committed notification work without
requiring broker publication. No admin HTTP routes, full session flow or provider
delivery is implemented in this batch. Explicit runtime-role provisioning and
populated rollout remain separate; existing-data migrations are not run implicitly.

**Stage 8a.0 (2026-11-16):** [Baseline](docs/phase-8a-stage-8a.0.md),
[ADR 0020](docs/adr/0020-admin-security-contracts.md) and the
[threat model](docs/security/phase-8a-threat-model.md) refine the target below into
implementation contracts: every admin method declares a capability, explicit
auth/self-service routes use narrow states, CSRF includes pre-login mutations,
and SQL registry/generation checks keep revocation authoritative through Redis
failures. Owner operations retain fresh step-up; viewer editorial/management
mutations remain denied. Nonce-authorized framework scripts are the sole inline
form permitted by the strict CSP. These are design decisions, not implemented
runtime or security acceptance. Development schema/role rollout and prior phase
gates remain separately recorded.

The dashboard can make the server fetch URLs, hide anyone's content, and run deletions. It is treated as the most sensitive surface in the system.

**Roles (least privilege):**

| Permission | viewer | editor | owner |
|---|:-:|:-:|:-:|
| View dashboard, feed health, audit log | ✓ | ✓ | ✓ |
| Test-preview sources, add sources (as pending) | | ✓ | ✓ |
| Approve, pause, or disable sources; retry feeds | | ✓ | ✓ |
| Edit categories, mappings, keyword rules, tags | | ✓ | ✓ |
| Review articles: approve, hide, re-tag; merge or split clusters | | ✓ | ✓ |
| Run reclassify and bulk jobs | | ✓ | ✓ |
| Log and verify removal requests | | ✓ | ✓ |
| **Execute** removal requests, edit the domain blocklist | | | ✓ step-up |
| Disable a whole publisher | | | ✓ step-up |
| Invite or remove admins, change roles, reset another admin's 2FA | | | ✓ step-up |

- Permissions are fine-grained strings (e.g. `sources.approve`). Roles map to sets of them in code, and a test locks that mapping.
- Every admin route declares `@requires("<permission>")`. A **default-deny** check at app start refuses to boot if any `/admin` route has no declared permission. A test walks every route against every role and asserts the matrix above, including that viewers get 403 on every mutation.

**Authentication:**
- Login is email + password, then TOTP, which is **mandatory** for every role. The session cookie is `__Host-session`, `HttpOnly`, `Secure`, `SameSite=Strict`, with an opaque 256-bit ID. Session data lives in Redis.
- Sessions expire after 30 minutes idle and 8 hours absolute. The session ID is rotated on login and on privilege change. Logout deletes the session server-side.
- **Step-up re-authentication:** owner-level actions require a fresh TOTP code entered within the last 5 minutes. A stolen session cookie on its own cannot execute deletions or change admins.
- **Passwords:** argon2id (OWASP parameters), minimum 12 characters, checked against a bundled offline list of breached and common passwords (no external API call). No forced periodic rotation (NIST 800-63B).
- **TOTP:** the secret is encrypted at rest (AES-GCM, key from SSM). Each code can be used once (replay protection), with ±1 step of clock drift allowed. Enrolment gives **10 single-use recovery codes**, stored hashed.
- **Brute force:** per-IP and per-account rate limits on login and TOTP. The account locks for 15 minutes after 5 failures. Responses and timing never reveal whether an email exists.
- **Onboarding:** the first owner is created by CLI (`flask admin create --role owner`). Owners invite others from the dashboard with a single-use invite link valid for 24 hours (only its hash is stored). The invitee sets a password and enrols TOTP before the account works. There is no self-signup and no emailed password reset. Recovery is by recovery code, an owner reset (step-up), or the CLI via SSM.
- **Safeguards:** the last remaining owner cannot be demoted or removed. Changing an admin's role, password, or 2FA revokes all of that admin's sessions.
- **Sessions page:** each admin can see their own active sessions (device, IP, last seen) and revoke them. Owners can revoke anyone's.

**Request security:**
- CSRF: `SameSite=Strict` plus a required `X-CSRF-Token` header (synchroniser token bound to the session) on all mutating requests. No CORS on `/api/v1/admin/*`.
- All input is validated by marshmallow schemas with length limits. Free-text fields (reasons, notes) are stored and rendered as plain text only. Admin-entered URLs go through the same SSRF guard and URL validation as ingestion.
- Rate limits: 60 mutations per minute per admin, 10 test previews per minute, 5 bulk jobs per hour.
- Destructive actions (disable publisher, execute removal, bulk hide) show an impact preview ("hides 1,240 articles, purges 980 images") and require typing the target's name. Reversible actions (hide, disable source) can be undone from their audit entry.

**Audit and alerting:**
- `audit_log` is append-only. The app's database role has `INSERT` and `SELECT` on it, but not `UPDATE` or `DELETE`. Each row records actor, role, action, entity, before and after values, IP, user agent, session ID, and request ID, written in the same transaction as the change.
- Logins (success and failure), step-ups, lockouts, and session revocations are audited too.
- **Security notifications** by email (Amazon SES) to all owners when: a new admin is invited, a role changes, 2FA is reset, an account locks out, a login comes from a new country, a removal request is executed, or a publisher is disabled.

**Admin frontend hardening:**
- Strict CSP with nonces, no inline scripts, `frame-ancestors 'none'`.
- `Cache-Control: no-store`, `noindex`.
- No admin data in `localStorage`. All admin state comes from the session-backed API.
- `admin/layout.tsx` redirects unauthenticated users for UX only. **The API is the only authority.**

**Network exposure:** `/admin` is on the same origin as the public site (so cookies stay first-party and strict). An optional nginx IP allowlist or VPN-only access for `/admin` and `/api/v1/admin` is open decision D20.

**Mobile:** the admin API uses cookie auth and is web-dashboard only. The public read API remains unauthenticated, so the React Native app needs nothing extra. If mobile admin is ever needed, it will get token auth as a separate ADR.

## 7d. Categorising and tagging (stage 5)

Phase 3 details are settled in [ADR 0002](docs/adr/0002-phase-3-implementation-contracts.md). Stage 3.1 supplies types/schema via migration `c31a001`. Stages 3.2–3.3 implement category resolution and alias tagging behind the read-only `ingestion.classifier.classify_entry` function. Stage 3.5 persists classification, flags, reviews, and daily unmapped observations in the article transaction. Stage 3.8 activates this in the full pipeline and prunes label observations older than 30 days. The default 81-tag dictionary is preserved; the 150-tag proposal and annotations are review drafts.

`services/categories.py` loads rules in two queries with autoflush disabled. `services/tags.py` caches immutable active-alias rules per Flask app, using a separate read connection to exclude uncommitted caller edits. Its reader protocol is `v:tag_dictionary`; a changed/missing prior version reloads immediately, with a hard 60 s dictionary age and a 5 s Redis-error retry backoff. Stage 3.6 publishes committed version bumps for Tag/TagAlias ORM mutations, including seed additions; raw SQL/Core table writers must register intent explicitly. Stage 5 returns additional flags and normalized unmapped labels along with ordered assignments; it neither commits nor mutates the input. Existing manual assignments can be passed explicitly and retain provenance; negative manual exclusions still require later storage design.

Categories and tags are both rule-based in v1: deterministic, explainable, and testable. No ML.

- **Categories (1–2 automatic categories per classification result):** the feed's `default_category_id` comes first. Next, feed labels resolve through `category_mappings` (feed, then publisher, then global); an ignored mapping stops lookup for that label. Then apply title keywords, with stable ties defined by ADR 0002. Unmapped labels are observed for the future dashboard. With no match, use Top Stories and `uncategorised`. Additive cross-feed merges and manual categories may leave an article with more than two categories; never delete links just to enforce the per-entry cap.
- **Tags (0–n per article):** the title and summary are normalised the same way as aliases, then matched against `tag_aliases` using whole-word matching. The alias set is loaded into memory per worker and refreshed when its cache version changes. Seed data: about 150 tags (federal and state officials, all 36 states + FCT, major organisations such as CBN, INEC, NNPC, EFCC, and recurring topics).
- **Editorial control:** admins manage tags and aliases in the dashboard, and can add or remove tags on an article (`source = manual`; automatic re-tagging never overwrites manual tags).
- **Future:** named-entity recognition (NER) can propose new tags into a review queue. That is post-v1 and needs an ADR.

## 8. Deduplication strategy

The pipeline checks in order and stops at the first match:

| Level | Match | Scope | Action |
|---|---|---|---|
| 1 | `(feed_id, guid)` | Same feed | Skip. The same item was re-served. |
| 2 | `url_hash` | Global | Skip and merge any new categories. Catches the same article in several feeds of one publisher (e.g. "Politics" and "Latest"). |
| 3 | `content_hash` within 72 h | Same publisher | Skip. Catches a republish under a changed URL or slug. |
| 4 | Title similarity across publishers | Global | **Not deduplicated.** Different outlets covering the same story are kept and attributed separately, then grouped into a story cluster in stage 6 (§8a). |

Uniqueness on `url_hash` is enforced by the database, so concurrent workers cannot both insert the same article. Very short or generic titles (fewer than 4 words, or in a stoplist such as "Live updates") are excluded from level-3 matching to avoid false merges.

## 8a. Story clustering (stage 6)

Deduplication answers "have we already stored this exact article?". Clustering answers "is this a different outlet's take on a story we already have?". Clustered articles are all kept and all attributed.

**Assignment algorithm (v1, Postgres-only):**

1. Candidates: articles from **other** publishers published within ±36 h, in a cluster not marked `is_locked`, and either sharing at least one primary category or at least 2 tags.
2. Score each candidate: `0.6 × trigram_similarity(title_normalised) + 0.4 × tag_jaccard`.
3. If the best score ≥ 0.30, join that article's cluster. Otherwise create a new cluster of one; scores from 0.25 up to, but excluding, 0.30 also propose a review suggestion. These defaults were selected on development pairs in Stage 3.4, replacing the initial 0.45/0.35 values.
4. Recompute the cluster: `article_count`, `publisher_count`, `last_updated_at`, `primary_category_id` (most common), and `lead_article_id` (earliest article from the publisher with the highest-quality signal: has an image, has a summary).
5. `score = publisher_count^0.8 × recency_decay(last_updated_at, half-life 6 h)`. This drives the "Top stories" ordering.

Thresholds and weights live in config and are tuned against a labelled fixture set of real Nigerian headlines (target: precision ≥ 0.9, recall ≥ 0.7). **Precision matters more than recall:** wrongly merging two different stories is worse than showing one story twice.

Stage 3.4 implements steps 1–3 as read-only proposals in `services/clustering.py`, with deterministic score/article-ID ties and complete streamed candidate scoring. For primary-category matching, the incoming classification's first ordered category is compared with the candidate cluster's primary category. Both sides exclude inactive tags when calculating overlap. Candidate reads do not reserve membership or acquire the assignment advisory lock. Stage 3.5's save service takes that lock before proposal reads, rechecks target eligibility, and commits article/link/review/aggregate writes together. `services/stories.py` recomputes public aggregates and preserves a valid locked manual lead; `services/reviews.py` upserts bounded open reviews. Stage 3.8 supplies classification from the pipeline; explicit legacy calls without classification keep singleton assignment. See [Stage 3.5 contracts and evidence](docs/phase-3-stage-3.5.md). The unchanged 300-pair fixture and its limitations are documented in [Stage 3.4 evidence](docs/phase-3-stage-3.4.md).

**Concurrency:** two workers ingesting related articles at the same moment could each create a separate cluster. Stage 6 takes a transaction-scoped Postgres advisory lock (`pg_advisory_xact_lock` on a fixed key) for clustering, so assignments are serialised. At about 25 articles/minute peak, the lock is held for milliseconds. If that ever becomes a bottleneck, the fix is a single-concurrency `clustering` queue, with no schema change.

Stage 3.5 uses the fixed signed-bigint key `0x4E41494A41535452` outside entry savepoints and requires READ COMMITTED isolation. The save service owns the outer commit/rollback; helpers only flush. Future membership/public-eligibility writers must use the same lock ordering. URL/GUID uniqueness races recover only their named article constraints; other integrity failures roll back and propagate. No HTTP or task dispatch occurs inside this critical section.

**Admin overrides:** admins can merge two clusters, split an article out into its own cluster, and change the lead article. Any manual edit sets `is_locked = true`, so the automatic pass never undoes it.

**Future (post-v1):** replace trigram scoring with sentence embeddings (pgvector) behind the same `stories.assign` interface.

ADR 0002 restricts automatic assignment to publicly eligible articles (visible, nonduplicate, active publisher/feed); held/hidden entries retain isolated membership. Public counts, lead, category, and score derive only from eligible members. Zero-eligible-member stories have zero counts/score and no lead, and Phase 4 omits them. Locked clusters are excluded from assignment; retention may repair aggregates without altering membership or a still-valid manual lead. ADR 0002 defines deterministic category/lead ties and current-time decay at read time.

## 9. Search

The [Phase 5 consumer/operator handoff](docs/phase-5-handoff.md) describes the current combined behavior of the stages below, including query syntax, filter errors, ranked cursor restarts, quotas and conditional HTTP. It records c510001 rollout/rollback, backup/restore limits, extension privileges and vector maintenance. Ordinary inserts/edits maintain the generated vector automatically; normalization/dictionary changes need reviewed recomputation and index rebuilding. Stage 5.10 changes documentation only and does not claim a new runtime verification or phase sign-off.

Stage 5.9 extends the isolated benchmark with the ADR 0010 search matrix, actual cache/capture classification, equivalent-query cold variants and coordinated setup/timed batches. Its SQL tuning ranks directly from the shared eligible-article SELECT, retaining the same score and visibility policy while eliminating a redundant Article self-join. Selective GIN plans, failed targets, correctness results and historical Phase 4 comparisons are recorded in [verification](docs/phase-5-verification.md). Performance and owner sign-off remain pending.

Stage 5.0 selects the implementation contracts in [ADR 0010](docs/adr/0010-search-contracts.md): versioned accent folding, strict query errors, weighted six-hour-decay ranking, 60-second ranked snapshots, publisher-only fuzzy fallback, a shared dedicated 30/minute query budget and bounded search response admission. See [the baseline report](docs/phase-5-stage-5.0.md). Stage 5.1 implements search storage at the owner's explicit request: migration **c510001 after c410001**, stored article vectors and GIN indexes, including the normalized publisher expression `lower(public.search_fold_v1(name) COLLATE "C")`. See [verification and maintenance guidance](docs/phase-5-stage-5.1.md). Stages 5.3 and 5.4 supply search and navigation services below; Stage 5.5 exposes the protected HTTP route. Phase 4 acceptance and hosted CI remain pending.

Stage 5.2 implements the query schemas, model-free NFC input/identity helpers and dedicated query errors; see [verification](docs/phase-5-stage-5.2.md). Publisher query mode has a separate schema; existing routes keep their current behavior until their integration stages. PostgreSQL remains the sole accent-folding/parser authority. Schema validation checks structure, input text and cursor syntax; later services check folded size, signatures and semantic match bounds.

Version 1 uses PostgreSQL full-text search. No extra infrastructure is needed.

Stage 5.3 implements bound SQL matching, filters, weighted/decayed ranking and bounded public projections in `services/search.py`. Owning reads use REPEATABLE READ/READ ONLY and a shared 2000 ms monotonic/statement budget; caller transactions are rejected without mutation. See [verification and the navigation handoff](docs/phase-5-stage-5.3.md).

Stage 5.4 adds signed ranked navigation via `services.search.list_search` and `services/search_navigation.py`: bounded ID snapshots, original 60-second expiry, query/filter/policy/generation binding and current membership checks. Identity drift retries fresh owning reads under the same budget; a fresh generation check protects return, and named fetches use a separate timeout-control cursor. See [verification and failure behavior](docs/phase-5-stage-5.4.md).

Stage 5.5 registers `GET /api/v1/search` through a thin Flask-Smorest route, with generated OpenAPI/types. It participates in the existing shared 120/minute quota and adds an independent Redis application-limit scope of 30/minute per socket peer through the same app-owned limiter. Invalid input, HEAD, conditional and unmatched search-namespace requests count before parsing; OPTIONS remains exempt. Exact search CORS follows existing origin/read-method rules. Limiter failure returns 503/Retry-After 5. SEARCH_RATE_LIMIT_PER_MINUTE is a validated code setting (1–30), with no environment override. Successes and problems are no-store; If-None-Match does not yield search 304 or validators until Stage 5.7. See [verification/HTTP behavior](docs/phase-5-stage-5.5.md). Publisher query mode joins the dedicated budget in Stage 5.6; current publisher discovery is unchanged.

- `search_vector` is a generated column: `setweight(title, 'A') || setweight(summary, 'B')`, using the `simple` text configuration with `unaccent`. `unaccent` is wrapped in an immutable function so it can be used in a generated column.
- **Why `simple`, not `english`:** the content mixes English, Pidgin, and Yoruba, Hausa, and Igbo names and terms. English stemming would mangle those. `unaccent` lets "Ọ̀yọ́" match "Oyo".
- Queries use `websearch_to_tsquery` (supports quotes and `-exclude`). Ranking is `ts_rank_cd × recency decay`.
- `pg_trgm` powers publisher-name autocomplete and fuzzy fallback.
- Search sits behind `services/search.py`. Moving to Meilisearch or OpenSearch later would change only that service, not the API contract.

Stage 5.6 adds optional `q` to publisher discovery through the existing publisher facade and a separate `services/publisher_search.py` query path. Presence selects strict query validation and shares search's dedicated 30/minute Redis scope; empty/repeated q counts too. Active literal prefix matches suppress fuzzy fallback; exact normalized names come first, then normalized name/slug/id. With no prefix and at least three folded characters, the identical indexed `lower(public.search_fold_v1(name) COLLATE "C")` expression uses `OPERATOR(public.%)`, a transaction-local 0.30 threshold and a strict `real`-precision >0.30 comparison. Fuzzy rank is similarity rounded to six decimals, then name/slug/id. Bounded snapshots freeze mode and IDs, with original expiry, signed query/policy/generation bindings and current activation/name rechecks. Owning retries and fresh generation checks share the 2000 ms budget. Unfiltered discovery/cursors/cache are unchanged; query mode cannot enter the old response-cache policy, and Stage 5.7 supplies its distinct bounded policy. See [verification and Stage 5.7 handoff](docs/phase-5-stage-5.6.md).

## 10. API design

Stage 5.7 adds query-specific policies in services/public_cache.py and the bounded model-free core/query_cache.py store. Navigation owns SQL and retries; cache fills never start a competing transaction or relabel an old read with a new scope identity. Keys bind the canonical query/filter/policy/generation/page and applicable rank epoch, while representations retain original snapshot references/mode. First-page hits reuse and validate the represented snapshot; continuation checks precede lookup, and a final fresh generation/snapshot/scope check precedes HTTP selection. Query cache hits do not recheck individual rows until materialization is needed. Encoded responses are bounded atomically at 128 entries, 1 MiB each and 16 MiB total in one hash, with Redis allocator overhead measured separately. Existing Phase 4 response policies and snapshot admission remain unchanged. Search freshness ends at its original next five-second rank epoch; publisher query freshness ends within materialization+60 seconds and the original snapshot deadline. Weak validators and original Age/deadlines use the existing HTTP adapter. Response-cache failure/admission refusal materializes no-store; snapshot/version dependencies and fail-closed limiting remain mandatory. See [Stage 5.7 evidence and writer audit](docs/phase-5-stage-5.7.md).

Conventions:

- **Base path:** `/api/v1`. A breaking change means `/api/v2`, and v1 stays live for at least 6 months after v2 ships, because mobile clients cannot be force-upgraded. Adding fields is non-breaking. Clients must ignore unknown fields.
- **JSON:** `snake_case` keys, ISO 8601 UTC timestamps, and an `{ "data": ..., "meta": {...} }` envelope.
- **Errors:** RFC 9457 `application/problem+json` with a stable machine-readable `code` field.
- **Pagination:** an opaque cursor encoding `(published_at, id)`, passed as `?cursor=…&limit=…` (limit ≤ 100). Offset pagination is not used: rows are inserted constantly and offsets would shift.
- **Docs:** Swagger UI at `/docs`, and the live spec at `/api/v1/openapi.json`. Both are disabled in production unless `API_DOCS_ENABLED=true`.
- **Contract:** the OpenAPI document is generated by Flask-Smorest and committed to `docs/openapi/v1.json`. CI fails if it changes without being regenerated. Frontend types are generated from it.
- **Caching (Phase 4 contract, ADR 0002):** `Cache-Control: public, max-age=60, must-revalidate` and `ETag` on list endpoints. The five-minute stale serving allowance is removed to match the 60-second failure fallback.
- **Rate limits (Stages 4.9/5.5–5.6):** 120 requests/minute per socket IP, shared across public news endpoints and workers using Redis fixed windows; search and publisher list query mode share an additional 30/minute scope. Invalid requests, HEAD, cache hits, and conditional requests count; probes, docs, and OPTIONS are exempt. Quota returns 429 problem+json/Retry-After; limiter outage returns 503/Retry-After 5. Forwarding headers are untrusted. Exact public CORS excludes admin; see [ADR 0008](docs/adr/0008-public-rate-limits-and-cors.md) and [ADR 0010](docs/adr/0010-search-contracts.md).
- **CORS:** explicit allowlist from config for the public read endpoints. No wildcard. **No CORS at all on `/api/v1/admin/*`**: the admin API is same-origin only.

**Milestone 1 health contract:** the existing paths are unchanged. `GET /api/v1/health` returns HTTP 200 `application/json` with `{ "data": { "status": "ok", "service": "naijanews-api", "version": "...", "time": "<UTC ISO 8601>" }, "meta": {} }`. It never probes dependencies. `GET /api/v1/health/ready` returns HTTP 200 with `{ "data": { "status": "ok", "checks": { "database": { "status": "ok", "latency_ms": 0.0 }, "redis": { "status": "ok", "latency_ms": 0.0 } } }, "meta": {} }` when both dependencies respond (latencies are measured). If either fails, it returns HTTP 503 `application/problem+json`: `type`, `title`, numeric `status: 503`, `code: "service_unavailable"`, `detail`, `instance`, `request_id`, and `checks` at the top level. Failed checks contain `status: "down"`, `latency_ms: null`, and only the exception class in `error`. Every response carries `X-Request-ID`. Marshmallow schemas and the committed `docs/openapi/v1.json` describe these shapes. This corrects the unsigned-off foundation implementation to its existing documented contract; it does not create a new API version.

Version 1 endpoints (all read-only):

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/health` | Liveness. 200 whenever the process can serve requests. Used by Docker healthchecks. |
| GET | `/api/v1/health/ready` | Readiness: checks DB and Redis |
| GET | `/api/v1/articles` | Latest articles (the NewsNow-style chronological list). Filters: `category`, `tag`, `publisher`, `since`, `cursor`, `limit` |
| GET | `/api/v1/articles/{id}` | Single article with publisher, categories, tags, and `story_id` |
| GET | `/api/v1/stories` | Top stories ranked by cluster `score`. Each story has a lead article, `publisher_count`, and the first 3 other outlets. Filters: `category`, `tag`, `cursor`, `limit`. |
| GET | `/api/v1/stories/{id}` | One story with all its articles from every outlet |
| GET | `/api/v1/tags` | Tags, filterable by `kind`, with `q` for autocomplete |
| GET | `/api/v1/tags/{slug}` | Tag detail |
| GET | `/api/v1/updates` | `?since=<version>` returns `{ version, new_count }`. A cheap poll behind the "N new headlines" banner. |
| GET | `/api/v1/categories` | Category list |
| GET | `/api/v1/publishers` | Publisher discovery; optional `q` enables prefix/fuzzy name autocomplete |
| GET | `/api/v1/publishers/{slug}` | Publisher detail |
| GET | `/api/v1/search` | `q` (required, 2–200 chars), `category`, `publisher`, `cursor`, `limit` |

Admin endpoints (session + TOTP + CSRF required; `Cache-Control: no-store`; excluded from the public OpenAPI doc and published as a separate `docs/openapi/v1-admin.json`):

| Method | Path | Purpose |
|---|---|---|
Every route declares a permission (§7c). The table lists the minimum role. "+SU" means step-up re-authentication is required.

| Method | Path | Min role | Purpose |
|---|---|---|---|
| POST | `/api/v1/admin/auth/login`, `/auth/totp`, `/auth/logout` | none | Session lifecycle |
| POST | `/api/v1/admin/auth/step-up` | viewer | Fresh TOTP for sensitive actions |
| GET | `/api/v1/admin/auth/me` | viewer | Current admin, role, permissions, CSRF token |
| GET, DELETE | `/api/v1/admin/auth/sessions[/{id}]` | viewer | Own sessions: list, revoke |
| POST | `/api/v1/admin/auth/recovery-codes` | viewer +SU | Regenerate own recovery codes |
| GET | `/api/v1/admin/dashboard/stats` | viewer | KPI cards and overview widgets |
| GET, POST | `/api/v1/admin/users`, `/users/invites` | owner +SU | List admins, invite |
| PATCH | `/api/v1/admin/users/{id}` | owner +SU | Change role, deactivate, reset 2FA, revoke sessions |
| POST | `/api/v1/admin/invites/{token}/accept` | none (token) | Set password and enrol TOTP |
| GET, POST | `/api/v1/admin/publishers` | viewer / editor | List (including inactive), create |
| GET, PATCH | `/api/v1/admin/publishers/{id}` | editor; disabling needs owner +SU | Detail, edit, `is_active` |
| GET | `/api/v1/admin/reviews` | viewer | Review queue, filter by `type`, `status`, `priority` |
| POST | `/api/v1/admin/reviews/{id}/resolve`, `/dismiss` | editor | Resolve with a typed action (approve, hide, merge, map, …) |
| POST | `/api/v1/admin/reviews/bulk` | editor | Bulk resolve, at most 500 items, runs as a job |
| GET, POST, PATCH, DELETE | `/api/v1/admin/mappings[/{id}]` | editor | Category mappings |
| GET | `/api/v1/admin/mappings/unmapped` | viewer | Unmapped feed labels with counts and samples |
| POST | `/api/v1/admin/mappings/impact` | editor | Preview: how many articles a mapping or rule change would affect |
| POST | `/api/v1/admin/jobs/reclassify` | editor | Start a bounded reclassify job |
| GET | `/api/v1/admin/jobs/{id}` | viewer | Job progress and result |
| GET, POST | `/api/v1/admin/removals` | editor | List, log a request |
| PATCH | `/api/v1/admin/removals/{id}` | editor | Record verification, decide approve or reject |
| POST | `/api/v1/admin/removals/{id}/execute` | owner +SU | Run the removal job (impact preview first) |
| GET, POST, DELETE | `/api/v1/admin/blocklist[/{domain}]` | owner +SU | Domain blocklist |
| GET | `/api/v1/admin/feeds/{id}/runs` | viewer | `fetch_runs` timeline with categorised errors |
| GET, POST | `/api/v1/admin/feeds` | viewer / editor | List with health stats and approval status. Create (starts as `pending`). |
| POST | `/api/v1/admin/feeds/test` | editor | Dry-run of stages 1–5 for a URL and `source_type`. Persists nothing. Returns parsed items, rejected items with reasons, and proposed categories/tags. Rate-limited. |
| POST | `/api/v1/admin/feeds/{id}/approve`, `/reject` | editor | Approval decision (audited) |
| GET | `/api/v1/admin/feeds/{id}/rejections` | viewer | Recent `rejected_items` for diagnosing a source |
| GET, PATCH | `/api/v1/admin/feeds/{id}` | viewer / editor | Detail, edit (a URL change resets to `pending`), pause or disable |
| POST | `/api/v1/admin/feeds/{id}/refetch` | editor | Enqueue an immediate fetch |
| GET, POST, PATCH | `/api/v1/admin/tags[/{id}]`, `/tags/{id}/aliases` | viewer / editor | Tag dictionary management |
| PUT | `/api/v1/admin/articles/{id}/tags` | editor | Set manual tags on an article |
| POST | `/api/v1/admin/stories/{id}/merge` | editor | Merge another cluster into this one |
| POST | `/api/v1/admin/stories/{id}/split` | editor | Move given articles out into a new cluster |
| PATCH | `/api/v1/admin/stories/{id}` | editor | Change lead article, lock or unlock |
| GET, POST, PATCH, DELETE | `/api/v1/admin/categories[/{id}]` | viewer / editor | Category CRUD. DELETE is blocked while articles still reference the category. |
| GET, PATCH | `/api/v1/admin/articles[/{id}]` | viewer / editor | Search all visibilities, set `visibility`, mark `duplicate_of` |
| GET | `/api/v1/admin/audit` | viewer | Paginated audit log |

Where a row shows "viewer / editor", reads need viewer and writes need editor.

The public API never exposes inactive publishers, inactive feeds' internals, `held` or `hidden` articles, or publisher-origin image URLs.

## 10a. Caching and invalidation (stage 7)

**Stage 7.9 local network proof:** [Verification](docs/phase-7-stage-7.9.md) and
[ADR 0018](docs/adr/0018-isolated-ingress-and-live-refresh-proof.md) add standalone
docker-compose.refresh.yml: only nginx publishes loopback ingress, application/data
services use a private internal network, and nginx alone also joins an edge network.
Normalized/encoded internal paths return 403 before proxying. Public denial/private
authentication gate fixture delivery; all seven ingestion stages and real Celery/
signed HTTP/cache/browser behavior are measured. The final 11-case proof passes,
including conservative 11.217s server and 34.091s banner bounds. This proves only
the disposable local profile; development delivery remains off and production
activation, TLS/AWS and existing-data migrations require separate rollout records.

**Stages 7.7–7.8 current implementation:** [ADR 0017](docs/adr/0017-guarded-news-cache-and-global-update-banner.md)
and [verification](docs/phase-7-stages-7.7-7.8.md) implement the Stage 7.0 refinement
of the target descriptions below: original-deadline guarded tagged news envelopes,
immediate authenticated invalidation and global-only no-store polling every
45 seconds plus at most two seconds jitter. Discovery/search/continuations/handoff
and errors remain uncached. The API updates response is always no-store, not 304
polling. Delivery is still disabled pending Stage 7.9 external denial and normal
commit/dispatcher proof; no production network boundary is claimed.

There are three cache layers. Stage 7 keeps all of them fresh without scanning or deleting keys.

| Layer | What | Freshness mechanism |
|---|---|---|
| API response cache (Redis) | Serialised list responses, keyed by endpoint + query + **scope version** | Version bump → new key. Old keys have a hard 60 s freshness lifetime (ADR 0002). |
| HTTP caches (browser, nginx micro-cache) | `Cache-Control: public, max-age=60, must-revalidate` + `ETag` | Weak ETags cover public JSON plus dependency/variant identity; original Age and fixed deadlines bound 304 freshness. |
| Next.js data cache | Server Component fetches tagged with `articles`, `category:<slug>`, `story:<id>`, etc. | Signed webhook → `revalidateTag()` |

**Scope versions (Stage 3.6 implemented):** Redis integers such as `v:global`, `v:category:politics`, `v:tag:tinubu`, `v:publisher:punch`, `v:story:812`. Future response keys and ETags must use `core.cache.read_versions(scopes).identity`, which combines the Redis runtime server ID, generation UUID, selected scope epochs, and counters. This prevents full resets, persisted restarts, partial eviction, or counter overflow from reviving old identities. Reads/increments are atomic Lua operations; no `KEYS`/`SCAN` or response-key deletion is used. Redis errors mean consumers bypass caching. Stages 4.7-4.8 implement the public response consumers in core.response_cache/services.public_cache and HTTP freshness in core.http_cache; Next.js cache consumption remains later work. See [ADR 0007](docs/adr/0007-public-response-cache-and-http-freshness.md).

`invalidate_after_commit` records scalar scopes on the owning session transaction. Successful savepoints merge intent into their parent; rollback, failed flush/commit, or session close discards it. Only the successful outer commit publishes versions and invokes the injected dispatcher, without business queries or task imports in core. Redis/dispatch failure is logged without failing committed news. Article saves capture all affected cluster-member scopes before commit. See [transaction and recovery evidence](docs/phase-3-stages-3.6-3.7.md).

**Who bumps what:**

| Event | Scopes bumped |
|---|---|
| Article saved (stage 6; implemented) | `global`, its story, and categories/tags/publishers of affected cluster members |
| Category label or story-lead metadata changes | Affected existing metadata/story/article scopes after commit; no image-ready events |
| Admin hides or approves a held article, disables a publisher or feed, edits categories, mappings, or tags, merges or splits stories, executes a removal | All affected scopes (disabling a publisher or executing a removal bumps `global`). A removal also issues a CloudFront invalidation for the purged images. |
| Retention prune (implemented) | `global` once plus affected story/member scopes captured before deletion; no effects for preview/no-op |

The admin event producers above remain later-phase work; image-ready events are retired. Stage 3.8 integrates URL duplicate metadata changes and service-owned retention. Retention captures affected scopes before deletion and recomputes surviving stories, including SET NULL duplicate references; the entire prune publishes `global` once. Dry run is SELECT-only and registers no intent. A no-op/log-only run has no public invalidation. Dictionary notifications use the internal `tag_dictionary` scope and do not send frontend tags.

**Next.js revalidation (Stage 3.7 sender implemented):** after commit, Redis accumulates tags for ten seconds per tag and a thin Celery task sends at most 100 tags to the configured origin plus `/internal/revalidate` (default `http://frontend:3000`). `core/revalidate.py` signs compact UTF-8 JSON with HMAC-SHA256 over `timestamp + "." + exact body`; headers are `X-Revalidation-Timestamp` and `X-Revalidation-Signature`. The future receiver must compare signatures in constant time, reject timestamps outside the 60 s past/future window, and accept repeated requests idempotently. Per ADR 0002, actual HTTP uses the separate fixed-destination helper inside `core/security.py`; publisher `safe_fetch` is unchanged. Caller URLs, redirects, and environment proxies are prohibited; time and byte limits are enforced.

Revision snapshots, owner leases, per-tag cooldowns, and bounded retry preserve arrivals during dispatch. A five-second beat sweep recovers lost enqueue/expired worker leases when enabled; attempts are capped at five per unchanged revision, including crashed consumers. Pending state is bounded and expires after 24 hours of inactivity. This is best-effort delivery, without a durable database outbox. The task uses the consumed `celery` queue. `REVALIDATION_ENABLED=false` by default; version bumps still run. Enable only after the Phase 7 receiver and external nginx denial for `/internal/*` exist. `.env.example` documents the origin and shared secret requirements.

**"Refresh feeds" for readers:** the home and category pages poll `GET /api/v1/updates?since=<version>` every 60 s while the tab is visible, using the Page Visibility API so hidden tabs stop polling. When `new_count > 0` they show an accessible "N new headlines" button (an `aria-live="polite"` region) instead of reshuffling the list under the reader. Push (SSE or WebSockets) is deferred. Polling a 304-friendly endpoint is cheaper to run on one server.

**Freshness contract for Phase 4/7:** successful version publication should make committed changes visible on the next API read; healthy debounced delivery targets about 10 s for server-rendered pages. Failure falls back to a hard 60 s data age across cache layers, preserving age rather than restarting it at each layer (ADR 0002). These consumer guarantees are not implemented by the backend sender alone.

## 11. Frontend

**Stages 7.10–7.11 checkpoint (2026-11-16):** [Verification](docs/phase-7-verification.md),
[handoff](docs/phase-7-handoff.md) and [ADR 0019](docs/adr/0019-public-frontend-acceptance-and-handoff.md)
provide the production browser/axe/mobile Lighthouse lab, exact required-case
ledgers and consumer/operator recovery. It extends the standalone protected
ingress with normally ingested fixtures and unchanged quotas. Heavy checks run
sequentially; only owned disposable resources are cleaned up. Full Phase 3–6
integration gates remain mandatory. Local implementation, measured outcomes,
environment activation, hosted execution and owner approval are separate states.
The verification ledger preserves failed and pending gates; no live migration,
production activation or hosted success is inferred from tooling delivery.

**Stage 7.9 checkpoint (2026-11-16):** [Verification](docs/phase-7-stage-7.9.md)
records a source-labelled production Next image, same-origin browser API reads,
real commit-to-page/banner evidence and verified all-profile cleanup. The pinned
Playwright 1.64.1 development library uses a fresh owned headless browser after
the in-app connector's Windows startup failure. Public denial covers 64 requests;
the browser preserves focus/rows and uses native refresh. No frontend UI/backend
runtime/API/schema/migration change is made. 347 frontend tests pass; Stage 7.10
retains full browser/axe/Lighthouse/assistive and inherited integration acceptance.
Development and production activation are not inferred from the local fixture proof.

**Stages 7.7–7.8 checkpoint (2026-11-15):** [Verification](docs/phase-7-stages-7.7-7.8.md)
and [ADR 0017](docs/adr/0017-guarded-news-cache-and-global-update-banner.md) record
first-page tagged envelopes with API-origin/variant identities, original deadline
checks outside Next cache and no stale serving after expiration. The Node-only
receiver validates Python exact-byte HMAC, past/future timestamps and bounded
UTF-8/tag batches before revalidateTag(tag, {expire: 0}); duplicate delivery is
idempotent. Compose shares the existing server-only secret without enabling delivery.
Home/category/tag update checks retain the rendered article baseline, suspend
hidden work, honor shared backoff and announce global counts without moving focus
or inserting rows. Explicit recovery requires feed replacement before new history;
native refresh resets both sections/cursors/baseline. 347 tests/build and 10 real
production cache/receiver cases pass. The 53-case page smoke retains five inherited
404 visibility failures; audit high gate passes with one moderate finding. Browser,
full inherited acceptance, hosted CI and owner sign-off remain pending. Next is 7.9
protected ingress and normal commit timing; worker delivery remains disabled.

**Stage 7.6 checkpoint (2026-11-15):** [Verification](docs/phase-7-stage-7.6.md)
and [ADR 0016](docs/adr/0016-bounded-progressive-pagination.md) record a shared,
bounded load-more client boundary over server-rendered public rows. Typed scopes
select fixed API operations; generation/seed identity guards discard obsolete
responses. ID deduplication preserves first-seen rows and API order. Five pages,
100 articles or 50 stories bound each list without evicting focused content or
silently truncating pages. Explicit Next/restart links remain the recovery path.
Home/category/tag frontend URLs separate cursor (latest) from stories_cursor
(ranked), each mapping only to its own endpoint's API cursor and preserving the
other section's server token in native links. Publisher/coverage/search contracts
remain strict. Search keeps explicit GET submission; no first-page auto-arrival
insertion, snapshot merge, polling or cache activation is introduced.
Shared Retry-After backoff, stable focus, native no-JavaScript links, coverage
identity and server read reuse are tested. One-worker Vitest now bounds local test
memory after startup timeouts; all 267 tests/21 files and production build pass.
53 HTTP cases retain five inherited dynamic404 failures; browser/assistive and
formal acceptance remain pending. Next is 7.7; refresh delivery remains disabled
until later receiver and external-path denial verification.

**Stage 7.5 checkpoint (2026-11-15):** [Verification](docs/phase-7-stage-7.5.md)
and [ADR 0015](docs/adr/0015-public-search-and-publisher-autocomplete.md) record the
dynamic /search page, native GET form and server-rendered article results through
the typed API client. Exact submitted q and category/publisher filters bind ordinary
next/restart links; the form omits cursors. NFC/Unicode text bounds follow the API,
while SQL syntax, accent folding, eligibility and ranking remain backend-owned.
An optional, cancellable publisher combobox uses literal API query mode, canonical
slugs and a browser-memory Retry-After gate; no storage, credential forwarding or
quota bypass is added. Search HTML stays no-store/noindex/no-referrer. Native
search/manual pagination work without scripts. Live article search/load-more,
tagged caching and polling remain later stages. 244 tests/build pass locally;
44 production HTTP cases retain five inherited dynamic404 visibility failures.
Browser/assistive and formal phase acceptance remain pending. Next is 7.6.

### Public UI design direction - owner revision (2026-11-15)

The target public UI is a utility-first, high-density editorial news wire with
original NaijaNews branding, inspired by NewsNow.co.uk and Bloomberg Terminal
light mode. This owner revision replaces the earlier 7.4a card/featured-panel
styling and system/serif typography as the direction for subsequent visual work.
It also supersedes those visual choices in ADR 0013, while preserving that ADR's
publisher-handoff behavior. The detailed contributor rules are in
[AGENTS.md](AGENTS.md#design-system--ui-rules-nigerian-news-aggregator).

[Stage 7.4c verification](docs/phase-7-stage-7.4c.md) records the local implementation:
compact rows, locally licensed Plus Jakarta Sans, actual category/source links and
client spacing controls around server-rendered children. [ADR 0014](docs/adr/0014-news-wire-ui-and-reading-density.md)
records the font provenance, hydration and no-extra-read decisions. 194 frontend
tests and production build pass; browser visual/zoom acceptance and the five
dynamic404 no-JavaScript failures remain open. Executed/cleared milestone plans,
checkpoints, verification reports and
evidence remain historical records; do not rewrite or reopen them. Subsequent
visual implementation and verification must be recorded separately.
[Stage 7.4c](milestone7_plan.md#stage-74c---apply-the-news-wire-ui-revision) implements
this revision before 7.5 search; the current search checkpoint is above. The existing
implementation checkpoints below describe what was delivered before this revision.

- **Layout:** Compact headline and story-cluster rows separated by crisp 1px
  horizontal rules (`border-neutral-200`) and tight vertical rhythm. No generic
  SaaS cards, drop shadows, glassmorphism, hero banners or stock thumbnail grids.
  Apply the same language across all public pages, handoff and page states, with
  readable mobile layouts, visible focus, keyboard access, AA contrast and 200% zoom.
- **Palette:** Newsprint `#FAF9F6` / white `#FFFFFF` surfaces; unread ink `#111827`;
  visited headlines/metadata `#6B7280`; editorial green `#006B3F` for active filters
  and section rules. Live indicators require working functionality. Breaking red
  `#B91C1C` is an inline badge backed by actual editorial data, never a loud banner
  or an inferred breaking label. Use CSS :visited without collecting browsing
  history, and verify actual colour/state contrast when implementing the design.
- **Category icons:** The palette applies to interface styling; preserve Phase 6's
  deterministic category colours, two-letter rules, reserved dimensions and NN
  fallback. Altering that shared web/mobile contract needs separate review. No
  publisher images, image storage or media proxy is introduced.
- **Typography:** Locally bundle IBM Plex Sans or Plus Jakarta Sans for UI/headlines,
  with a system sans-serif fallback and headline line-height 1.35. Timestamps and
  counters use locally bundled JetBrains Mono or tabular-nums; semantic time values
  and WAT display remain. Do not introduce remote font requests or copy site assets.
- **Topic bar:** Horizontal scrolling with keyboard access. Suggested editorial
  labels are Top Stories, Politics, Economy & Naira, Super Eagles, NPFL,
  Tech & Startups, Entertainment and States. Destinations must resolve to existing
  public API categories/tags; Top Stories may use the ranked-feed anchor. Examples
  are not taxonomy definitions or permission to invent slugs, expose unavailable
  links or seed/change the database implicitly. Configure additional topics through
  real editorial data before showing them.
- **Density:** Add functional Compact | Cosy | Comfortable row-spacing controls,
  with an accessible selected state and stable focus. Keep a readable server-rendered
  default without JavaScript; preserve API order, counts, cursor bindings and content.
- **Clusters:** Present lead headlines with actual attribution/time/coverage counts,
  indented sub-sources and inline topic tags. Story-list other_outlets contains
  publisher identities only. Individual report headlines come from the existing
  story-coverage operation, with current eligibility and pagination retained. Avoid
  a coverage request per cluster on initial feed render; retain normal Compare
  navigation without JavaScript and never fabricate report headlines.

The redesign preserves the Flask/API-first and server-only origin boundaries,
server-rendered core content, safe text and existing quotas/caching contracts.
7.4b still resolves public article IDs, opens the handoff in a safe new tab, allows
immediate same-tab Continue and Stop, and automatically continues after two visible
seconds with hidden/stale/Back safeguards and no-store/noindex/no-referrer. API
article.url remains the publisher URL. Advertising stays inactive/collapsed; this
revision does not enable tracking, campaigns, refresh delivery or database changes.

### Existing implementation checkpoints and frontend boundaries

**Owner scope update (2026-11-15):** [ADR 0013](docs/adr/0013-modern-ui-and-branded-publisher-handoff.md)
adds 7.4a modern UI and 7.4b branded publisher handoff before search 7.5.
[Stage 7.4a](docs/phase-7-stage-7.4a.md) implements the visual system and reusable
original Brand/BrandMark with local system fonts and text/CSS artwork. Its offline
fixture previews use actual components/production CSS. Visual acceptance is pending;
7.4b is implemented locally; see [verification](docs/phase-7-stage-7.4b.md). The web
handoff resolves public article IDs through the API, provides immediate Continue
and a short branding transition, and reserves an inactive future ad-slot interface.
It does not change v1 publisher URLs or add a publisher-fetch proxy.

**Stage 7.0 decisions:** [ADR 0012](docs/adr/0012-public-frontend-integration.md)
and [baseline](docs/phase-7-stage-7.0.md) specify the subsequent implementation.
They refine ?10a's generic cache/polling descriptions: guard original representation
age outside a tagged envelope cache; use immediate webhook expiration, dynamic
no-store HTML, uncached discovery/search/continuations, and global-only no-store
updates every 45 seconds while visible. No runtime frontend change is claimed.

The frontend now has the Stage 7.1 typed public API client and Stage 7.2 shared shell, headline/story lists and time/state components; see [verification](docs/phase-7-stages-7.1-7.2.md). [Stages 7.3-7.4](docs/phase-7-stages-7.3-7.4.md) deliver server-rendered home/category/tag/story/publisher pages with ordinary cursor links, bounded category resolution and request-scoped read/metadata reuse. Search, interactive load-more and signed refresh remain subsequent stages. Canonicals use configured SITE_URL only; blocking metadata preserves missing-resource HTTP 404 before streaming. Successful news pages render visible HTML without scripts; the production smoke retains four framework dynamic-404 view failures without JavaScript, as recorded in the stage report. Runtime response rules are generated from OpenAPI alongside TypeScript declarations. Browser-safe client.ts exposes fixed public operations; server.ts supplies the internal origin under server-only. All current requests are no-store; tagged caching/receiver remain Stage 7.7. Common time snapshots prevent initial relative-time hydration drift.

- Pages are Server Components using `API_INTERNAL_URL` through a server-only adapter. ADR 0012 defines guarded tagged freshness instead of a blanket `revalidate: 60`; browser operations use the shared typed client with a public same-origin or explicit development base.
- The frontend never talks to the database or Redis. It is just another API client, like the mobile app will be.
- The typed client is generated from OpenAPI, so a contract change breaks the frontend build, not production.
- Home page: "Top stories" (clusters by score, each showing the lead headline plus "+N outlets") above the latest chronological headlines. Category and tag pages use the same two sections, filtered.
- `/stories/[id]` lists every outlet's version of one story, so readers can compare coverage.
- Server Component fetches are tagged (`articles`, `category:<slug>`, `story:<id>`, …) so `/internal/revalidate` can refresh exactly the affected pages (§10a).
- Headline links use the shared articleHref helper to open `/out/[id]` with `rel="noopener noreferrer"` and `target="_blank"`, show NaijaNews branding, then continue after two visible seconds to the validated publisher in that tab; manual Continue and Stop remain available. Publisher name and relative time remain visible. ADR 0013 governs this web journey. API article.url remains the publisher URL.
- Category icons use the Phase 6 text/CSS component with reserved dimensions and a neutral NN fallback. Provide the full category label when the icon conveys information; hide decorative duplicates from assistive technology.
- `/admin/*` pages are client-rendered against the same-origin API. They get `noindex`, `Cache-Control: no-store`, and a stricter CSP, and are never statically generated.
- Accessibility: semantic lists and headings, visible focus states, AA colour contrast, keyboard-navigable category nav, and an axe check in Playwright. Full WCAG conformance still needs manual testing with assistive technology.

## 12. Security

| Threat | Mitigation |
|---|---|
| SSRF via feed URLs or redirects | Resolve DNS and reject private, loopback, link-local, and metadata IPs. Re-check after every redirect. http(s) only. Ports 80 and 443 only. |
| XML attacks (XXE, entity expansion) | feedparser does not resolve external entities. Malicious fixtures in tests guard against regressions. 5 MB body cap. |
| Stored XSS from feed content | Store **plain text only** (nh3 strips HTML). The frontend never uses `dangerouslySetInnerHTML`. |
| Malicious links (`javascript:`) | Article and image URLs are validated as http(s) at ingestion and again at serialisation. |
| Abuse / scraping of our API | Rate limits, caching, and no unbounded queries (limit cap, query length cap). |
| SQL injection | SQLAlchemy only. No string-built SQL. FTS input goes through `websearch_to_tsquery` as a bound parameter. |
| Secrets | Read from env only, with `.env` git-ignored. gitleaks runs in CI. The app fails to start if required secrets are missing in prod. |
| Container exposure | Non-root images. In prod only nginx is published. Postgres and Redis stay on the internal network, with Redis password-protected. |
| Supply chain | Lockfiles committed. Dependabot. pip-audit and pnpm audit in CI. Pinned base image digests. |
| Response headers | CSP, HSTS, `X-Content-Type-Options`, `Referrer-Policy`, `frame-ancestors 'none'`. |
| Malicious images (decompression bombs, polyglots, SVG scripts, EXIF leaks) | Magic-byte sniffing, SVG rejected, Pillow pixel cap, re-encode to WebP (the original bytes are never served), metadata stripped. |
| Image proxy abuse | No on-demand proxy endpoint exists. Only URLs found in ingested feeds are fetched, through the SSRF guard. |
| Admin account takeover | argon2id with a breached-password check, mandatory TOTP with replay protection, lockout, rate limits, short sessions, server-side revocation, new-country login alerts, audit log. |
| Stolen admin session cookie | `HttpOnly`/`Secure`/`__Host-` cookie, 30-minute idle timeout, step-up TOTP for owner actions, session list with revoke. |
| Privilege escalation | Role → permission map locked by test. Default-deny at app start. A route × role matrix test. Last owner protected. Role changes revoke sessions and notify all owners. |
| Malicious or mistaken admin (insider) | Least-privilege roles, impact previews, type-to-confirm, 7-day grace before hard delete, append-only audit (DB-enforced), owner notifications. |
| CSRF on admin | Same-origin `SameSite=Strict` `__Host-` cookie plus a session-bound CSRF token. No CORS on admin routes. |
| SSRF via admin-entered feed URL | The same guard as ingestion. `test_feed` is rate-limited and audited. |
| Missing authz on new admin routes | `@requires(permission)` on every route. The app refuses to start if any admin route has none, plus the route-walking tests. |
| Forged removal request (impersonating a rival publisher) | Verification from the publisher's own domain or a contact confirmed via their website, evidence recorded, editor verifies and owner executes. |
| ReDoS via keyword rules | Rules are plain words and phrases, matched by a precompiled word-boundary matcher. No admin-supplied regex. |
| Invite link leakage | Single-use, 24-hour expiry, only the hash stored. The account is not usable until TOTP is enrolled. |
| AWS credentials | EC2 instance IAM role scoped to the one S3 bucket and the backup prefix. No static AWS keys on the box or in `.env`. |
| Compromised feed injecting off-site links | Publisher `allowed_domains` check in stage 3. Violations go to `rejected_items` and are visible on the dashboard. |
| Unapproved sources | The scheduler only runs `approved` sources. Approval is audited. |
| Forged revalidation requests | HMAC-signed webhook with a timestamp (60 s window), internal network only, `/internal/*` denied at nginx. The debounce also caps the request rate. |
| XML attacks in sitemap adapter | Parsed with `defusedxml`. Same size caps and malicious fixtures as RSS. |

## 13. Testing strategy

| Layer | Tooling | What |
|---|---|---|
| Unit | pytest | Normaliser, canonical URL, dedup hashing, cursor codec, SSRF guard, backoff maths, categoriser |
| Integration | pytest against real Postgres (transaction rolled back per test) | Services, FTS queries, `ON CONFLICT` behaviour, full pipeline run on fixture feeds |
| Ingestion | respx (mocked httpx) + `tests/fixtures/feeds/` | Recorded real publisher feeds, malformed feeds, XXE / billion-laughs samples, redirect-to-private-IP. **Tests never hit the network.** |
| API | Flask test client + schema validation | Status codes, envelope, pagination stability, error format, rate limits, CORS |
| Frontend unit | Vitest + Testing Library | Components, formatting, API client error handling |
| Pipeline stages | pytest, one test module per stage | Each of the 7 stages tested in isolation with table-driven cases, plus one end-to-end pipeline test per adapter |
| Clustering quality | pytest + `tests/fixtures/clustering/labelled.yaml` (about 300 real headline pairs labelled same/different story) | Precision ≥ 0.9 and recall ≥ 0.7 enforced as a test. Threshold changes must keep it green. |
| Cache invalidation | pytest + Redis | Versions bump only after commit (not on rollback). Every event in the §10a table bumps the expected scopes. The revalidation debounce collapses a burst into one call. |
| Category icons / image retirement | Vitest + Testing Library; pytest + PostgreSQL | Unicode/selection fixtures, accessibility/contrast, no asset fetch, null API compatibility, lead and schema retirement |
| Admin security | pytest | **Route × role matrix:** every admin route against anonymous, viewer, editor, owner, and owner without step-up, asserting the expected 401/403/2xx. 403 without a CSRF token. The app refuses to start when a route lacks a permission. TOTP replay rejected. Lockout, session expiry and rotation. Role change revokes sessions. The last owner cannot be demoted. Invite tokens are single-use and expire. |
| Audit | pytest | Every mutating admin route writes exactly one audit row in the same transaction (a parametrised test over all routes). `UPDATE`/`DELETE` on `audit_log` fails under the app's database role. |
| Admin workflows | pytest + Playwright | Each of the six workflows in §7b end to end, including the removal execution job running twice with the same result (idempotent). |
| E2E | Playwright against the seeded compose stack | Home → category → outbound link, search, keyboard nav, axe scan. Admin: login + TOTP → add feed via test preview → disable publisher → articles disappear publicly. |

SQLite is not used for tests, because the schema depends on Postgres features (FTS, `ON CONFLICT`, arrays, generated columns). Planned coverage gates in CI are 85% for the backend overall and 95% for `ingestion/`, `services/dedup.py`, `services/clustering.py`, and `core/cache.py`. These gates are not enforced yet; the current milestone's local verification is recorded in §15.

## 14. Observability and operations

- Structured JSON logs with a request ID (API) or task ID (worker) in every line.
- The `fetch_runs` table answers "is feed X healthy?". A CLI command `flask feeds status` summarises failures.
- Health endpoints feed Docker healthchecks. Beat uses `app.core.beat.HealthcheckedScheduler`, which preserves Celery's persistent scheduler and writes an atomic monotonic heartbeat after each completed tick. Its returned sleep is capped at 10 seconds, including empty schedules and tasks due far in the future. The Docker probe accepts heartbeats up to 90 seconds old, with a 30-second startup grace, 15-second probe interval, and three failures before unhealthy. It never uses Redis connectivity or the schedule database mtime as evidence of Beat health. A lazy introspection instance does not touch the heartbeat.
- Beat health proves recent scheduler-loop progress, which is stronger than process existence, but does not prove successful dispatch or periodic task execution. Broker outages, task failures, and worker backlog require task-level monitoring. Long process suspension or a scheduler tick blocked over 90 seconds can fail the probe; Docker health status alone does not restart a container. There are no production periodic tasks in Milestone 1.
- Redis extension state belongs to each Flask app in `app.extensions`; the shared accessor resolves `current_app`. Commands return connections to the app's pool. Request/context teardown never disconnects that pool because other requests or worker tasks may be active. A weak finalizer closes it on app collection or process exit; `redis_client.close_app(app)` is only for an explicitly retired app after all its work has drained.
- Phase 9: Sentry, CloudWatch agent (CPU, memory, disk, container logs), and alarms for disk > 80%, the readiness check failing, and no new articles in 30 minutes.

## 14a. Deployment: AWS EC2 (single server)

EC2 is a good fit for this. One instance running Docker Compose matches the modular monolith and keeps operations simple. AWS also covers the pieces a single server shouldn't handle alone: S3 and category icons without media storage, S3 for backups, and IAM for credentials.

| Item | Choice |
|---|---|
| Instance | `t4g.large` (2 vCPU, 8 GB, ARM/Graviton). Postgres, Redis, API, 2 workers, and Next.js fit comfortably. Multi-arch images are built in CI. Fallback if ARM causes problems: `t3.large`. |
| Region | `eu-west-1` (Ireland) or `eu-west-2` (London): mature, cheaper, and good latency to Lagos. `af-south-1` (Cape Town) is an opt-in region and is not closer to Lagos in network terms. CloudFront's Lagos edge serves images locally either way. Final choice: D11. |
| Disk | 50 GB gp3 EBS, encrypted. Postgres data on a named volume. |
| Network | Elastic IP. Security group: 443 and 80 from anywhere. **No port 22.** Admin shell access via SSM Session Manager. |
| TLS | nginx + Let's Encrypt (certbot container, auto-renew). |
| Secrets | SSM Parameter Store (SecureString), rendered to `.env` on deploy by `infra/scripts/deploy.sh`. |
| AWS credentials | Instance IAM role: S3 read/write on the media bucket and backup prefix only. |
| Backups | Nightly `pg_dump` → S3 with versioning, 30-day lifecycle. Weekly EBS snapshots via Data Lifecycle Manager. Restore rehearsed quarterly. |
| Deploy | CI builds and pushes images to ECR. `deploy.sh` (run via SSM) pulls, runs migrations, then `docker compose up -d`. A few seconds of API restart during deploys is accepted for v1. |
| Infra as code | Terraform in `infra/aws/`. Nothing created by hand in the console. |

Accepted trade-off: a single instance is a single point of failure. Recovery is a restore from snapshot plus the latest `pg_dump`. Target recovery time ≈ 1 hour, maximum data loss ≈ 24 hours of articles, which feeds would largely re-supply anyway. The path to scale is to move Postgres to RDS and Redis to ElastiCache, then run the API and workers on ECS. The containers need no changes for that.

## 15. Implementation phases

Each phase ends with green CI (lint, typecheck, tests, audits), starting with the workflow delivered in Phase 0 Milestone 2. Milestone 1 used local and Docker verification before CI existed. Each phase needs your sign-off before the next one starts.

### Phase 0: Foundations

Delivered as two milestones.

**Milestone 1 — Backend foundation: complete** (no domain features)

Completion is confirmed by the current user instruction. [docs/milestone-1-review.md](docs/milestone-1-review.md) preserves the earlier remediation and verification evidence; its “pending sign-off” and “Milestone 2 has not started” statements describe that earlier checkpoint.

`create_app()` factory, `extensions.py`, env-based `config.py` (python-dotenv), Flask-Smorest with OpenAPI 3 and Swagger UI at `/docs`, Flask-SQLAlchemy + Flask-Migrate wired to PostgreSQL, Redis + Celery (`FlaskTask` app context, beat), `/api/v1` Blueprints, health endpoints, problem+json error handling, JSON logging with request IDs, CORS allowlist, Docker Compose (api, postgres, redis, worker, beat), `.env.example`, ADR 0001, and pytest tests.
- `docker compose up` starts api, postgres, redis, worker, and beat, and all become healthy.
- `GET /api/v1/health` returns 200 with a request ID header. `GET /api/v1/health/ready` returns 200 when the DB and Redis are reachable, and 503 problem+json when either is down.
- `/docs` serves Swagger UI. `/api/v1/openapi.json` is a valid OpenAPI 3 document.
- Unknown routes and unhandled exceptions return `application/problem+json`, with no stack trace leaked.
- CORS headers are sent only for allowlisted origins.
- The app refuses to start in production with a default `SECRET_KEY`, a missing `DATABASE_URL`, or a wildcard CORS origin.
- `flask db upgrade` runs against Postgres (there are no models yet).
- The Celery worker executes a `ping` task through Redis.
- pytest passes, covering the app factory, config validation, health, errors, CORS, and the OpenAPI document.

**Milestone 2 — Tooling and frontend shell: complete**

CI pipeline (ruff, mypy, import-linter contracts from §5, pytest, pip-audit, bandit, ESLint, tsc, Vitest, gitleaks), pre-commit hooks, Makefile, the Next.js placeholder page calling the health endpoint server-side, and the `frontend` service in Compose.
- CI fails on any lint, type, import-boundary, test, or audit error.
- The Next.js placeholder page renders and shows the API health status.

The step sequence and verification are tracked in [milestone2_plan.md](milestone2_plan.md). The following review records the workspace as of **2026-11-02 (Africa/Lagos)**.

| Plan step | Status | Evidence |
|---|---|---|
| 1. Backend tooling additions | **Complete** | `mypy`, `import-linter`, `pip-audit`, and `bandit` are pinned in both dev dependency lists. Strict mypy and six import contracts are configured. `backend/app/py.typed` exists and is included in a built wheel. Host Ruff, formatting, mypy, and import checks pass; Python 3.12 Docker mypy passes. |
| 2. Makefile | **Complete** | All 12 specified targets exist. The `openapi-export` service in the `tools` profile makes the public spec writable only during export; ordinary services retain a read-only `/docs` mount. `types` invokes the frontend OpenAPI generator. Frontend lint, typecheck, tests, and build pass. GitHub Actions and Git-history secret scanning are configured. |
| 3. Frontend scaffold | **Complete** | Next.js App Router health page, generated OpenAPI types, strict TypeScript, Tailwind, ESLint, Prettier, pnpm lockfile, Node 22 Dockerfile, and Vitest tests are present. The frozen install, ESLint, TypeScript, Prettier, Vitest, and production build pass; the home route is dynamic. |
| 4. Docker Compose updates | **Complete** | `frontend` waits for the API and uses `http://api:5000`. The optimized shared image `naijanews-backend:dev` and production-dependency frontend image `naijanews-frontend` built cleanly and run healthy in Compose, serving HTTP 200 with API status Healthy. |
| 5. Pre-commit hooks | **Complete** | Ruff, Gitleaks, and staged-file ESLint are configured and installed at `.git/hooks/pre-commit`. `pre-commit run --all-files` passes on all hooks across the repository. |
| 6. GitHub Actions CI | **Complete** | Backend matrix (Python 3.12/3.13), frontend checks and build, dependency audits, contract drift checks, and pinned Gitleaks Git-history scan are configured in `.github/workflows/ci.yml`. |
| 7. Verification | **Complete** | Backend lint/types/imports/tests/Bandit, installed-package audit, real PostgreSQL/Redis integration (both host and container), frontend lint/types/format/tests/build/audit, and reproducible contract generation pass. Gitleaks scanned git commits with 0 leaks found. |

**Historical Phase 0 checkpoint (2026-11-02):** Milestone 2 and Phase 0 were complete; Phase 1 was next then. Checks below preserve that checkpoint. Current status is in this document's opening status and the Stage 3.0 baseline report.

Current checks:

| Check | Result |
|---|---|
| `python -m ruff check .` | Passes: clean on all backend files. |
| `python -m ruff format --check .` | Passes: 33 files checked, all formatted. |
| `python -m mypy app` | Passes: strict on 20 source files. |
| `lint-imports` | Passes: six contracts kept, none broken. |
| `python -m pytest` | Passes: 61 unit/API tests passed. |
| `test_dependencies.py` | Passes: real PostgreSQL 16 and Redis 7 readiness check passed both on host and inside Docker Compose. |
| `pip-audit` + `bandit` | Passes: no known vulnerabilities, 0 issues found. |
| `pnpm --dir frontend lint` | Passes: ESLint clean. |
| `pnpm --dir frontend typecheck` | Passes: `tsc --noEmit` clean. |
| `pnpm --dir frontend format:check` | Passes: all files match Prettier code style. |
| `pnpm --dir frontend test` | Passes: Vitest unit tests pass. |
| `pnpm --dir frontend build` | Passes: Next.js production build succeeds. |
| `pnpm --dir frontend audit` | Passes: 0 high/critical vulnerabilities. |
| `openapi-typescript` drift check | Passes: generated schema.d.ts matches committed spec byte-for-byte. |
| `gitleaks` Git history scan | Passes: 0 leaks found. |
| `pre-commit run --all-files` | Passes: all 4 hooks pass. |

Step 1 verification also built a wheel containing `app/py.typed` and passed host Ruff, formatting, strict mypy, import checks, and 61 unit/API tests; Python 3.12 Docker mypy passed on a separate run. The step 2 review checked all 12 required Makefile targets and validated Compose configuration. The dedicated service regenerated `docs/openapi/v1.json`; the first export changed the prior file, the second produced identical bytes, and all five health-contract tests passed against it. GNU Make was unavailable on this Windows host, so its equivalent Compose command was used directly. Backend and frontend audits, real PostgreSQL/Redis integration, and frontend checks pass locally. GitHub Actions has not run here because this workspace has no Git metadata. `uv.lock` and the admin OpenAPI spec remain absent. Generated frontend types are checked in. The frontend runtime image now installs production dependencies only, and backend Compose services share one image tag. After local verification, generated host frontend dependencies and caches were cleared to recover disk space. See AGENTS.md for current commands and prerequisites.

### Phase 1: Data model and seed data
Core models (publishers, feeds with `source_type` and `approval_status`, categories, tags, tag_aliases, articles, article_categories, article_tags, story_clusters, images, fetch_runs, rejected_items), first migration, `infra/postgres/init` extensions, and seed YAML (10 launch publishers with `allowed_domains`, categories, about 150 tags with aliases). Plus `flask seed`.
- `flask db upgrade` from an empty DB succeeds, and `downgrade base` round-trips.
- `flask seed` is insert-only and idempotent. Running it twice creates no duplicates, and it never overwrites rows an admin later edited.
- Constraint tests prove that a duplicate `url_hash` and a duplicate `(feed_id, guid)` are rejected, and that every article has a `story_cluster_id`.

### Phase 2: Ingestion stages 1–4 and 6 (fetch → parse → normalise/validate → dedup → save)
Source adapters (`rss`, `news_sitemap`), fetcher with SSRF guard, normaliser, validator, dedup, save with single-article clusters and the feed's default category only (full stage 5 comes in Phase 3), Celery tasks, beat schedule, backoff, `flask feeds fetch <id>`.
- Each stage has its own test module. `pipeline.py` has one end-to-end test per adapter.
- The scheduler never picks `pending` or `rejected` sources (tested).
- With fixture feeds, running the pipeline twice inserts each article exactly once.
- The same article in two feeds of one publisher is stored once with both categories.
- An entry linking outside the publisher's `allowed_domains`, with a missing title, or older than 7 days is dropped and recorded in `rejected_items` with the right reason. The rest of that fetch still succeeds.
- Feeds pointing at, or redirecting to, `127.0.0.1`, `10.x`, `169.254.169.254`, or `file://` are rejected with a logged error.
- XXE and billion-laughs fixtures (RSS and sitemap) do not expand and do not crash the worker.
- A 304 response records `not_modified` and inserts nothing.
- A failing feed's `next_fetch_at` follows the backoff formula, and the feed auto-disables after 20 failures.
- Summaries containing `<script>` are stored as plain text.
- Against the live stack, at least 8 of the 10 launch publishers ingest successfully within 15 minutes (via RSS or news sitemap). Any that fail are documented with a reason and replaced or dropped.
- The 180-day retention job deletes expired articles, their links, and empty clusters, and prunes `fetch_runs` and `rejected_items` older than 30 days. Tested with frozen time.

### Phase 3: Stages 5, 6 and 7 (categorise and tag, story clustering, cache invalidation)

Implementation is ready for review through Stage 3.10. The dedicated integration
job provisions PostgreSQL 16/Redis 7, initializes extensions, applies migrations,
and requires the quality, concurrency, cache, retention, and cross-process gates
without skips/xfails. It uploads JUnit and JSON quality/dispatch artifacts. Local
proof uses two spawned Celery workers and the real Redis broker; 30 commits produce
one signed request observing all committed rows. See the handoff for measured
quality limitations and the pending hosted run/owner sign-off. Phase 4 endpoint delivery remains gated; independent Stage 4.1 foundations were implemented at the owner's request.
`classifier.py` (categories + alias tagging), `services/clustering.py` + `services/stories.py` with the advisory lock, `core/cache.py` scope versions with after-commit hooks, revalidation task with debounce.
- Tagging: "President Bola Tinubu meets CBN governor in Abuja" gets the tags Tinubu, CBN, and Abuja (FCT). Whole-word matching means "Edo" does not match inside "Credo".
- Clustering meets precision ≥ 0.9 and recall ≥ 0.7 on the labelled fixture set, enforced as a test.
- The same story from Punch, Vanguard, and Channels lands in one cluster with `publisher_count = 3`. A second Punch article on a different story does not join it.
- Two concurrent workers ingesting related articles produce one cluster, not two (tested with parallel transactions).
- A locked cluster is never changed by automatic assignment.
- Cache versions bump only after commit. A rolled-back save bumps nothing.
- A fetch that adds 30 articles triggers at most one revalidation call per affected tag within the 10 s debounce window.

### Phase 4: Public read API

Stage 4.1 implements explicit public schemas, strict queries (default limit 20, maximum 100), and signed cursor primitives. Bad cursors return 400; other invalid query values return 422. [ADR 0003](docs/adr/0003-public-contract-foundations.md) defines these contracts and remaining service responsibilities. Stages 4.3-4.6 now provide article/discovery/story/polling routes, arrival-backed paging, and bounded navigation snapshots. [ADR 0005](docs/adr/0005-phase-4-public-endpoints.md) and [ADR 0006](docs/adr/0006-story-ranking-and-update-polling.md) record the implemented protocols. Stages 4.7-4.8 add versioned public response caching and conditional GET/HEAD with original Age and bounded deadlines; see [ADR 0007](docs/adr/0007-public-response-cache-and-http-freshness.md). Stage 4.9 implements distributed limits and exact public CORS; see [ADR 0008](docs/adr/0008-public-rate-limits-and-cors.md). Stages 4.10–4.11 add required integration/contract gates, isolated performance tooling and the [public API handoff](docs/phase-4-handoff.md). [ADR 0009](docs/adr/0009-public-api-acceptance-and-isolated-benchmarks.md) documents transaction-safe snapshot retries and the c410001 filter indexes. Phase acceptance remains pending.

Story category/tag filters match the same eligible member; SQL rank uses distinct
outlets across all eligible members. Five-second UTC evaluation epochs and
60-second snapshots freeze order/scores while public leads/counts/outlets remain
live. Story detail pages use story-bound arrival-watermark cursors. Polling uses
signed 24-hour versions and one SQL statement for both committed boundary and
eligible count, independent of Redis; all polling responses are no-store.

Article, story, tag, category, publisher, and updates endpoints. Cursor pagination, problem+json errors, Redis response cache keyed by scope versions, ETag/304, rate limits, CORS, committed OpenAPI.
- Paging through 500 seeded articles while new rows are inserted yields no duplicates and no gaps.
- `GET /stories` orders by score: a story covered by 5 outlets in the last hour outranks a single-outlet story from 10 minutes ago.
- After a new article commits, the next `GET /articles` reflects it (version bump), while an unchanged scope still returns 304 on conditional requests.
- `GET /updates?since=<v>` returns the correct `new_count` and answers in under 20 ms p95.
- `limit=1000` is clamped or rejected. An invalid cursor returns 400 problem+json.
- Every response validates against `docs/openapi/v1.json`, and CI fails if the spec is stale.
- Exceeding the rate limit returns 429 with `Retry-After`.
- p95 latency for `GET /articles` is under 100 ms on 100k rows (measured locally).

### Phase 5: Search
FTS column and index, search service and endpoint, ranking, trigram publisher autocomplete.
- Searching "Tinubu" returns matching titles ranked above summary-only matches.
- "Oyo" matches "Ọ̀yọ́". Quoted phrases and `-exclusion` work.
- `EXPLAIN` shows the GIN index is used, and p95 is under 150 ms on 100k rows.
- Empty, 1-character, and >200-character queries return 400.

### Phase 6: Category icons and publisher-image retirement

The owner replaced image proxying with two-letter category icons; see ADR 0011 and
[the staged implementation plan](milestone6_plan.md). Implementation is local;
verification/visual, hosted and owner acceptance statuses are recorded separately.

- Politics displays PO, Business BU: category letters rendered as text/CSS with no remote assets.
- Category selection, Unicode casing and NN fallback follow the documented web/mobile contract.
- Icons have reserved dimensions, AA contrast and appropriate decorative/accessible labeling.
- Ingestion stops image candidate collection and metadata registration; article availability and the seven stages are preserved.
- Automatic leads no longer prefer images; valid locked manual leads and clustering quality remain intact.
- The v1 `image` property remains null; publisher-image URLs never appear in public responses.
- Legacy image schema and retention queries are retired only after compatible code is deployed, with migration/recovery evidence.
- No media storage, MinIO, processing workers or AWS media provisioning is introduced. Local acceptance, hosted CI and owner sign-off remain distinct.

### Phase 7: Public frontend MVP

Stages 7.0–7.11 are implemented locally with acceptance pending; see the
[current verification](docs/phase-7-verification.md) and
[consumer/operator handoff](docs/phase-7-handoff.md). The owner added
7.4a modern UI and 7.4b branded publisher handoff before 7.5 search; see ADR 0013
and the updated plan. Modern visual delivery is explicit work, not deferred to
7.10 verification. Future advertising integration remains outside these stages.
Home (top stories + latest), category, tag, story, publisher, and search pages. Generated API client. Tagged fetches, the `/internal/revalidate` route, and the "N new headlines" poller. Responsive headline lists with category letter icons. Error and empty states.
- Pages are server-rendered and work with JavaScript disabled, except "load more", live search, and the new-headlines banner.
- A new article appears on its category page within 15 s of commit with no manual refresh of the server cache (revalidation webhook). The open page shows the "N new headlines" banner within 60 s.
- An unsigned, wrongly signed, or expired revalidation request is rejected. `/internal/*` returns 403 through nginx.
- Polling stops while the tab is hidden. The banner is announced by screen readers and does not move focus.
- Every headline shows publisher and relative time, and opens a branded ID-based handoff in a new tab before the publisher (Stage 7.4b); manual continuation and safe destination resolution remain available.
- Headlines use the Phase 6 category letter component, with no image fetch and no layout shift (CLS < 0.1).
- Lighthouse scores on mobile: Performance ≥ 90, Accessibility ≥ 95. The Playwright axe scan reports no violations.
- Playwright E2E passes in CI against the compose stack.

### Phase 8a: Admin security foundation
`accounts`, `audit`, and `notifications` modules. Roles and permissions, default-deny registration, login + TOTP + recovery codes, step-up, sessions page, invites, CSRF, rate limits, append-only audit with database grants, security emails. The admin shell UI (login, account, users) only. **No operational features yet.** Security is built and reviewed before anything it protects.
- Login requires password + TOTP. 5 bad attempts lock the account for 15 minutes. Error messages and response timing never reveal whether an account exists.
- The route × role matrix test passes for every admin route. Adding a route without `@requires` makes the app fail to start (tested).
- Owner actions are rejected without a step-up in the last 5 minutes, even with a valid session.
- A TOTP code cannot be used twice. A recovery code works once, then is consumed.
- Sessions expire after 30 minutes idle and 8 hours absolute. Logout and role changes invalidate sessions server-side immediately.
- Invite links are single-use and expire after 24 hours. The invited account cannot do anything until TOTP is enrolled.
- The last owner cannot be demoted or deactivated.
- `UPDATE` and `DELETE` on `audit_log` fail under the app's database role.
- Owners receive an email (console backend in dev, SES in prod) for each event listed in §7c.
- An OWASP ASVS Level 2 checklist for authentication and session management is reviewed and committed under `docs/security/`.

### Phase 8b: Operations dashboard
The `dashboard`, `reviews`, `removals`, and `admin_jobs` modules, category mappings, article flags and visibility, and the six workflows in §7b, plus their UI.
- The overview shows the four KPI cards (active publishers, articles indexed, feed success rate, pending reviews) with correct values on seeded data, and loads in under 300 ms (60 s cache).
- **Sources:** register → preview → approve → articles appear. Disable stops fetching immediately. Editing a URL sends the source back to pending. Blocklisted domains cannot be added.
- **Failures:** the feed detail shows categorised errors and rejected-item samples. An auto-disabled feed creates a review item.
- **Mappings:** mapping an unmapped label shows the impact preview count, and the reclassify job re-categorises only automatic categories within 7 days.
- **Questionable articles:** a seeded "Sponsored:" article is `held` and invisible publicly until approved. Hide and "duplicate of" work and are reversible from the audit log.
- **Clusters:** a grey-zone pair creates a suggestion. "Distinct" means it is never suggested again. Merge and split lock the cluster.
- **Removals:** an unverified request cannot be approved. Execution needs owner + step-up + a typed name. It hides articles, purges S3 images, invalidates CloudFront, and blocklists the domain for a full opt-out. Running it twice gives the same result. Content is hard-deleted after 7 days.
- The test preview persists nothing: database row counts are unchanged, asserted in the test.
- Every operational change (source, mapping, tag, review decision, cluster edit) refreshes the affected public pages within 15 s.
- Disabling a publisher stops its fetches and hides its articles from all public endpoints within 60 seconds. Re-enabling restores them.
- No workflow in this phase requires a code change or deploy to operate.
- Every admin mutation writes exactly one audit row with before/after values, in the same transaction.
- Every page is usable by keyboard. KPI cards and charts have text alternatives. The axe scan passes on all admin pages.
- Playwright E2E covers all six workflows for an editor, and confirms a viewer sees no mutation controls and gets 403 if they call the API directly.

### Phase 9: AWS deployment and production hardening
Terraform (EC2, security group, IAM role, S3, CloudFront + OAC, ECR, SSM parameters, DLM snapshots), prod compose with nginx + Let's Encrypt, deploy script, backups, CloudWatch, Sentry, load test.
- `terraform apply` from scratch plus `deploy.sh` produces a working HTTPS site. No console clicks are needed.
- Only ports 80 and 443 are open. Port 22 is closed, and shell access works via SSM.
- No static AWS keys exist on the instance or in the repo. S3 access works through the instance role.
- securityheaders.com grade A on both the site and `media.` domains.
- The nightly backup lands in S3, and a restore to a fresh instance is rehearsed and documented (target ≤ 1 hour).
- CloudWatch alarms fire in a test for disk > 80%, readiness failing, and no new articles in 30 minutes.
- A load test sustains 200 req/s on the public read API from cached and uncached paths without errors.

### Phase 10+ (future, not in initial scope)
Embedding-based clustering (pgvector), NER-suggested tags, WebAuthn/passkeys for admins, public removal-request form, SSE/WebSocket push, push notifications, the React Native app, and user accounts and preferences.

## 16. Architectural risks

| # | Risk | Impact | Mitigation |
|---|---|---|---|
| R1 | **Copyright / publisher ToS.** Republishing excerpts and images may breach terms. | Legal / takedown | Store title plus a short excerpt only, always link out, honour robots.txt, keep a takedown process, and get legal review before launch. |
| R2 | **Feed quality.** Some Nigerian outlets have broken, stale, or Cloudflare-protected feeds, or none at all. | Coverage gaps | Track per-feed health. Validate the publisher list in Phase 2. HTML scraping is explicitly **out of scope**. |
| R3 | **Storing and serving publisher images.** Making copies of images is a stronger copyright exposure than hotlinking. | Legal / takedown | Thumbnails only (≤ 640 px), always attributed and linked to the source, 180-day expiry, article hide plus image purge on takedown. Include this explicitly in the legal review (R1). |
| R4 | **Dedup false positives** from generic titles merging distinct stories. | Missing articles | Short-title stoplist, publisher-scoped content hash, 72 h window, tests with real examples. |
| R5 | **Celery beat duplication** if more than one beat container runs. | Double fetches | Beat is a single replica. Per-feed Redis locks make double scheduling harmless anyway. |
| R6 | **Search quality for local languages.** The `simple` config has no stemming. | Weaker recall | Accepted for v1. The search module is swappable. Revisit with real query logs. |
| R7 | **Unbounded table growth.** About 50 feeds × 30 items/hour gives roughly 1M rows/year. | Slow queries, storage | Composite indexes, 180-day retention (about 500k live rows), partitioning by month if needed later. |
| R8 | **Modular monolith erosion.** Over time, boundaries blur. | Hard to change | import-linter contracts in CI, ADRs for any boundary change. |
| R9 | **API contract drift** breaking the shipped mobile app. | Mobile outages | Committed OpenAPI, CI diff check, additive-only changes in v1, 6-month deprecation policy. |
| R10 | **Single EC2 instance is a single point of failure.** | Downtime during an instance failure | Snapshots, nightly dumps, Terraform rebuild, recovery target ≈ 1 h. Documented path to RDS/ECS. |
| R11 | **Admin dashboard expands the attack surface.** It adds a write API, auth, and admin-triggered outbound requests. | Defacement, SSRF pivot, data loss | Mandatory TOTP, same-origin strict cookies, CSRF tokens, route-walking authz test, audit log, soft-delete only, shared SSRF guard. |
| R12 | **Image processing load** (CPU and memory spikes from Pillow) on the same box as Postgres. | API latency during ingestion bursts | Separate `media` queue with concurrency 2, container memory limits, pixel cap. Monitored in Phase 9. |
| R13 | **Lost TOTP device** with no email reset flow. | Admin lockout | Recovery codes, an owner reset (step-up), CLI reset (`flask admin reset-2fa`) via SSM. At least 2 owners at launch. |
| R18 | **Admin is internet-facing** on the same origin as the public site. | Credential-stuffing and probing target | Mandatory TOTP, rate limits, lockout, alerts. Optional IP allowlist or VPN (D20). |
| R19 | **Review queue overload.** Too many flags and editors stop reading them. | Real problems missed | Flags tuned on real data in Phase 8b, probation sampling (1 in 5), priority ordering, auto-dismissing stale low-priority items, queue age shown on the overview. |
| R20 | **Removal request legal obligations** (deadlines, evidence) are unclear. | Legal exposure | 72 h default deadline shown on the dashboard, permanent evidence trail. Policy and timelines confirmed in the legal review (D15). |
| R21 | **Hold flags hide legitimate news** (false positive "sponsored"). | Delayed stories | Only two hold flags (sponsored, spam). Held count shown on the overview. Thresholds editable by owners. |
| R14 | **Clustering false merges.** Two different stories are grouped together (e.g. two separate "Lagos flood" stories a day apart). | Misleading story pages | Precision-first thresholds, ±36 h window, labelled test set gate, admin split + lock. |
| R15 | **Alias tagging ambiguity.** Short or common words wrongly match (e.g. "Delta" the state vs the airline). | Wrong tags | Whole-word matching, minimum alias length (4 characters unless all-caps, like "CBN"), an ambiguous-alias list that requires a second matching tag before applying, admin edits. Tag precision is monitored from manual-removal counts. |
| R16 | **Cache invalidation fan-out.** A busy fetch bumps many scopes and triggers many revalidations. | CPU load on Next.js, cache churn | Versioned keys (O(1) bump), 10 s debounce per tag, TTL backstop. |
| R17 | **Cluster serialisation lock** becomes a bottleneck under heavy load. | Ingestion lag | Lock is held for milliseconds at current volume. Escape hatch: a dedicated single-concurrency clustering queue. |

## 17. Decisions

### Resolved

| # | Decision | Outcome |
|---|---|---|
| D1 | Deployment target | Single AWS EC2 instance running Docker Compose, plus S3/CloudFront/SSM/ECR (§14a). |
| D2 | Article retention | 180 days, then hard delete, including orphaned images. Audit log is kept indefinitely. |
| D3 | Images | Proxied: fetched at ingestion, re-encoded to WebP, served from S3 via CloudFront (§7a). |
| D4 | Admin interface | **Revised:** operations dashboard (§7b) with KPI overview and six workflows: sources, feed failures, category mappings, article review, duplicate clusters, removal requests. Security model in §7c: viewer/editor/owner roles, mandatory TOTP, step-up for owner actions. |
| D5 | Story clustering | **Revised: in v1** as part of the seven-stage pipeline. Rule-based trigram + tag scoring (§8a). Embeddings are post-v1. |
| D16 | Ingestion pipeline | Seven stages: fetch approved source → parse → normalise/validate → check existing → categorise/tag → save + cluster → invalidate/refresh (§7). |
| D17 | Approved source types | `rss` and `news_sitemap` in v1. New adapters need an ADR. No HTML scraping. Every source needs admin approval before it is fetched. |
| D6 | API framework | **Final: Flask + Flask-Smorest + Marshmallow, with Flask-SQLAlchemy and Flask-Migrate.** FastAPI and other ASGI frameworks are out of scope. Recorded in `docs/adr/0001-flask-backend.md`. |
| D23 | Backend code layout | Layer-based packages (`models/`, `schemas/`, `services/`, `api/v1/`, `ingestion/`, `tasks/`) with domains as files inside each layer. No separate repository layer (§5). |
| D7 | Python dependency manager | uv. |
| D8 | Launch publishers | 10 outlets seeded at launch, then managed from the dashboard: Punch, Vanguard, Premium Times, Channels TV, TheCable, The Guardian Nigeria, Daily Trust, BusinessDay, Nairametrics, Pulse Nigeria. Feed URLs are verified in Phase 2. |
| D9 | Click-through analytics | Out of v1. |
| D10 | User accounts / personalisation | Out of v1. Admin accounts only. |

### Still open (none block Phase 0)

| # | Decision | Recommendation | Needed by |
|---|---|---|---|
| D11 | AWS region | `eu-west-1` (Ireland). | Phase 9 |
| D12 | Domain name (site + `media.` subdomain) | You own or register it. Route 53 or an existing DNS provider is fine. | Phase 9 |
| D13 | Initial category taxonomy | Top Stories, Politics, Business, Economy, Tech, Sports, Entertainment, Lifestyle, Health, World, Opinion. Editable in the dashboard. | Phase 1 |
| D14 | Admin accounts at launch: names and roles | At least 2 owners (see D22), plus editors as needed. | Phase 8a |
| D15 | Legal review of excerpt + thumbnail storage (R1, R3) | Before public launch. | Phase 9 |
| D18 | Seed tag dictionary (about 150 people, places, organisations, topics) | I draft it, you review. Editable in the dashboard afterwards. | Phase 3 |
| D19 | Removal request intake | v1: admins log requests received by email. A public form (with CAPTCHA and rate limits) later, if volume justifies it. | Phase 8b |
| D20 | Network restriction for `/admin` | Leave it open (protected by TOTP) for v1, since editors on mobile networks have changing IPs. Add an nginx IP allowlist or Tailscale/WireGuard later if the editors' IPs are stable. | Phase 9 |
| D21 | Email provider for security notifications | Amazon SES in the same AWS account. | Phase 8a |
| D22 | Who holds the owner role at launch | At least 2 named people. | Phase 8a |
