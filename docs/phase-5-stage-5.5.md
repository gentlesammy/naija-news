# Stage 5.5 — Protected search HTTP endpoint

Date: 2026-11-13. Starting commit: `09f18d3`. The owner's explicit Stage 5.5
request authorizes this implementation while Phase 4 performance/sign-off and
hosted CI remain pending. This stage adds no migration or dependency.

## Requests and responses

`GET /api/v1/search` accepts exactly `q`, `category`, `publisher`, `limit` and
`cursor`. The Flask-Smorest route loads SearchQuerySchema, calls only
`services.search.list_search`, and serializes SearchListSchema. SQL, ranking,
eligibility and transactions remain in the existing search services.

Examples:

```text
/api/v1/search?q=Tinubu&category=politics&limit=20
/api/v1/search?q=Oyo&publisher=punch
/api/v1/search?q=%22fuel%20subsidy%22%20-petrol
/api/v1/search?q=Tinubu&limit=100&cursor=<opaque-token>
```

Required `q` is NFC-normalized and end-trimmed, then measured as 2–200 Unicode
code points. PostgreSQL's versioned accent folding and `simple` web-search parser
provide phrase, OR and exclusion matching. Category/publisher filters combine
with AND. Limits default to 20 and accept 1–100. No tag, offset, sort, total count,
HTML highlights or exposed relevance scores are added.

The success envelope is `{data: [ArticleView, ...], meta: {next_cursor, has_more}}`.
No matches are an empty 200 with null next_cursor and false has_more. Image stays
null. Existing public eligibility and nested projection rules apply. Signed
ranked cursors retain their original 60-second expiry and query/filter/policy/
database-generation bindings. New arrivals require a new traversal; missing,
expired, tampered or evicted navigation requires removing the cursor to restart.
See [Stage 5.4](phase-5-stage-5.4.md) for ordering and transaction guarantees.

| Status/code | Trigger | Consumer action |
|---|---|---|
| 200 | Matching page or no matches | Follow meta.next_cursor while has_more |
| 400 invalid_search_query | Missing/blank/short/long/control input or unbounded semantic query | Correct q |
| 400 invalid_cursor | Bad signature/binding, expired/evicted snapshot or unreadable continuation | Explicitly restart without cursor |
| 404 not_found | Unknown category or missing/inactive publisher filter | Correct filter |
| 422 validation_failed | Unknown/repeated keys, invalid limit or slug syntax | Correct arguments |
| 429 rate_limited | Either Redis quota exceeded | Wait numeric Retry-After seconds |
| 503 service_unavailable | Limiter failure, search budget/dependency failure or snapshot capacity | Retry after 5 seconds |

Validation precedence remains limiter → structural arguments → query text → cursor
syntax → SQL folding/size → signed binding → semantic query → filter resolution.
Problems use application/problem+json, numeric status, stable code and request ID.
Limiter outage takes precedence over invalid continuation and cannot be treated
as the snapshot layer's 400 restart condition.

## Protection and HTTP policy

- Search consumes the existing shared 120/minute news budget and a dedicated
  30/minute budget per socket IP, across app instances/workers using Redis fixed
  windows. The same app-owned limiter and Redis pool enforce both.
- The dedicated ApplicationLimit has scope `search`; the existing scope remains
  `global`. Equal configured numeric limits still use distinct keys.
  SEARCH_RATE_LIMIT_PER_MINUTE is a code security setting, default 30, validated
  as an integer from 1–30. It is not a new environment variable.
- Namespace checks precede route/argument validation. Missing/repeated q,
  malformed queries, HEAD, If-None-Match, invalid methods and unmatched descendants
  count. Library enforcement order determines whether a rejected read increments
  the other quota; no cross-quota rejection-accounting guarantee is introduced.
- OPTIONS, probes and documentation remain exempt. Socket identity ignores
  forwarding headers and normalizes IPv4-mapped IPv6 to the same peer bucket.
- There is no local limiter fallback. Redis increment or reset-time failures
  return 503/Retry-After 5, even with otherwise valid input; recovery uses the
  existing shared windows.
- Exact `/api/v1/search` namespace CORS follows configured literal origins and
  GET/HEAD/OPTIONS rules. Search-extra, unknown namespaces, admin and write
  methods receive no CORS. Credentials are never allowed cross-origin.
- Search successes, preflight and problems are no-store through the existing HTTP
  hook. No search response cache, ETag, Age, Expires or 304 is advertised. A valid
  If-None-Match request still returns 200 and consumes quotas. HEAD performs the
  protected read and returns headers/content length with an empty body.

Publisher query mode is Stage 5.6. Its eventual presence-based q detection joins
the same dedicated scope, including empty/repeated q. Existing publisher requests
retain their current schema, response shape, cache behavior and shared quota.
Stage 5.7 must add explicit search cache/admission/freshness policies before
introducing validators; it must preserve these pre-validation protections.

## Verification

The initial focused run passed **94 tests in 51.81 seconds**, covering the new
HTTP slice, existing public rate limits, schema parsing and security configuration.
Six continuation/limiter-precedence cases were added afterward and are included
in the final regression. The strict typing override extends the existing,
commented Flask-Smorest untyped-decorator module list; no service typing is relaxed.

The final full run passed **982 tests, including 429 integration tests**, with
no skips/xfails, in **749.66 seconds**. All 47 search HTTP cases pass, alongside
the retained Phase 3 gates and all 14 Phase 4 requirement groups. The 54 existing
warnings concern Flask-Migrate's get_engine deprecation. Ruff lint/format passes
on 202 files, strict mypy on 101 application files, all six import contracts and
Bandit pass. Frontend lint, typecheck, formatting, both Vitest tests and the
production build pass. OpenAPI and frontend types regenerate identically.

The pinned-requirements pip-audit found no known vulnerabilities. Gitleaks at the
workflow-pinned image digest scanned all 24 commits (about 3.70 MB) with no leaks.
The host pnpm executable could not validate the npm registry certificate, including
an attempt with NODE_USE_SYSTEM_CA=1. A read-only mount of the same frontend
package/lock files into the existing frontend image completed the audit using
Corepack pnpm 9.12.2 and normal TLS validation: the high-severity gate exits 0,
with zero high/critical findings and one existing moderate minimatch 10.2.6
advisory, [GHSA-g3hv-75wg-m249](https://github.com/advisories/GHSA-g3hv-75wg-m249).
No dependency pins changed. The auxiliary JSON advisory capture exits 1 for this
finding; its vulnerability counts and raw hash are retained in the evidence.

```powershell
docker compose run --rm --no-deps api pip-audit -r requirements.txt -r requirements-dev.txt
docker compose run --rm --no-deps -e COREPACK_ENABLE_DOWNLOAD_PROMPT=0 -v './frontend:/app:ro' frontend corepack pnpm audit --audit-level high
```

Final full-suite evidence is recorded in
[stage550-verification.json](evidence/phase5/stage550-verification.json).
The standalone Windows runner uses a unique project with tmpfs PostgreSQL/Redis,
applies migrations through c510001, requires the Phase 3/4 acceptance gates and
cleans its disposable containers/network. Development volumes are never used.

```powershell
./infra/scripts/test-backend.ps1 -PytestArgs @('--require-integration', '--phase3-evidence-dir=test-results/phase550-final', '--junitxml=test-results/phase550-final/all.xml', '-o', 'junit_family=xunit1', '-q', '--tb=short', '--show-capture=no')
docker compose run --rm --no-deps api sh -c "ruff check . && ruff format --check . && python -m mypy app && lint-imports && bandit -r app -q"
./infra/scripts/check-contracts.ps1
```

Tests validate actual success, query/filter/cursor errors, quota/outage problems
and bodyless HEAD against committed OpenAPI. Real-service cases cover accent and
phrase/exclusion matches, no matches, filters, changed page size, signed
continuation failures, multi-app/concurrent quotas, distinct equal-valued scopes,
window expiry, socket identity, conditional requests, OPTIONS, exact CORS and
limiter recovery. Existing Phase 4 contract/cache/validator cases remain required.

## Operations and remaining gates

Apply existing migration c510001 after c410001 before running the search API;
follow [Stage 5.1](phase-5-stage-5.1.md) for populated upgrades and rollback.
No development database migration, ingestion, deployment, volume cleanup or
publisher activation was performed by this implementation. D18 remains inactive
and refresh delivery remains disabled until Phase 7.

The generated public OpenAPI and frontend types include search. This is an API
slice; the frontend remains a health shell until Phase 7. Autocomplete is Stage
5.6, response caching/validators Stage 5.7, mandatory Phase 5 acceptance Stage 5.8
and isolated 100k search performance Stage 5.9. No search p95, hosted CI or phase
sign-off is claimed. Existing Phase 4 latency failures remain open.
