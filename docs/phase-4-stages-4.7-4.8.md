# Stages 4.7–4.8: Response caching and conditional HTTP

Date: 2026-11-10. Local implementation and verification complete.
Hosted CI, phase sign-off, and D18 activation remain deferred by the owner.

## Delivered behavior

All nine article, category, tag, publisher, and story operations now use explicit
public response-cache policies. Redis entries contain schema-allowlisted JSON,
original timestamps, fixed deadlines, committed dependency identities, and
navigation references. No GET changes business tables or commits a transaction.
Each final response still passes its Marshmallow schema.

Relevant committed changes move readers to a new cache key; rollback does not.
Unrelated scopes retain metadata validators. Version reads surround cache hits and
fills, one retry is allowed, and sustained churn or uncertain Redis availability
uses no-store without a validator. Cache parsing checks integrity, size, shape,
absolute age, and schema compatibility. Active writer sessions cannot populate or
consume shared results.

Public news responses carry ETag, Cache-Control, Age, Date, Expires, and Vary.
If-None-Match supports weak/strong equivalents, multiple values, and wildcard
matching for GET/HEAD. A 304 has no body and preserves freshness, CORS, and request
ID headers. Health, updates, and problems use no-store. The public contract and
generated frontend types document these protocol responses.

Sixty seconds is the maximum data lifetime from materialization. Repeated hits and
304s retain that original age. Story responses expire at the next five-second
epoch; cursor/snapshot deadlines can shorten any affected page. Missing navigation
state and invalid database generations still fail before a cached continuation
can be returned. [ADR 0007](adr/0007-public-response-cache-and-http-freshness.md)
records the dependency table, ownership, bounds, and failure policy.

## Client example

```bash
curl -i 'http://localhost:5000/api/v1/tags/abuja'
# Copy the ETag, including its quotes, from the previous response:
curl -i 'http://localhost:5000/api/v1/tags/abuja' -H 'If-None-Match: W/"<validator>"'
```

An unchanged response can be HTTP 304 with no JSON body. Use the previously stored
body and the returned freshness headers. A 59-second cache hit carries Age: 59;
it cannot grant another sixty seconds of freshness. No-store fallback ignores
If-None-Match and returns a complete 200 response.

## Verification

| Check | Result |
|---|---|
| Mandatory Python 3.12/PostgreSQL 16/Redis 7 suite | **682 passed**, including **253 integration tests**, no skips; **690.31 seconds** |
| New cases | 21 integration, 17 unit, and 2 API contract cases |
| Unit/API cases included in the full suite | 429 passed |
| Focused PostgreSQL/Redis cache suite | 21 passed in 62.95 seconds |
| Focused host cache/API/health-contract checks | 25 passed |
| Ruff lint / format | Passed; 174 Python files |
| Strict mypy | Passed on 94 application files |
| Import boundaries | All six contracts kept |
| Bandit | Passed |
| Public contracts | OpenAPI and frontend types regenerated; explicit deterministic regeneration passes |
| Frontend | Lint, strict types, formatting, both tests, and production build pass |
| Dependency audits | Backend: no known vulnerabilities; local project is not on PyPI. Frontend: required high-severity threshold passes; one existing moderate advisory remains |
| Secret scans | Full Git history (17 commits) and tracked/untracked change contents: no leaks found |

The 34 warnings are existing Flask-Migrate get_engine deprecations. Tests use
isolated PostgreSQL/Redis and mocked publisher HTTP, never development data or
live publisher requests. Host Python 3.14 checks supplement the Python 3.12
container acceptance run. Test durations are not HTTP latency measurements.

The isolation regression failed before the fix: an independent writer committed
a new tag name while the reader held a repeatable-read snapshot; a retry returned
the older name. After ending the owning read transaction before each attempt,
both read-committed and repeatable-read cases pass. Caller-owned writer state is
separately tested to remain uncommitted and excluded from shared caching.

Coverage includes all resource families; original age/expiry and 59-second 304s;
lost publication; metadata updates in embedded articles; real save-service commit
and rollback; independent PostgreSQL writers during cache fill; sustained churn;
corrupt, missing, evicted, and reset Redis state; GET/SET/version outages; active
writer sessions; generation resets; missing/expired navigation; epoch boundaries;
HEAD; wildcard/list validators; and CORS/preflight/error/health/polling regressions.
Warm metadata hits are tested to issue no SQL or commit. Required integration
cases are enforced alongside all existing ingestion and quality gates.

```powershell
./infra/scripts/test-backend.ps1
./infra/scripts/test-backend.ps1 -PytestArgs @('tests/integration/test_public_response_cache.py', '-q')
```

## Operations and remaining work

No new migration, dependency, or configuration is required. Apply existing
**c430001** before current API/workers. The response namespace is
public:responses:v1; old entries expire naturally and no keyspace scan/deletion is
used by application reads or invalidation. Snapshot resource bounds are unchanged.
Response entries are individually bounded to 4 MiB and expire within sixty seconds.

Writers must retain their existing post-commit invalidation and arrival obligations;
raw SQL is not an automatic publication interface. Restore/generation rotation and
traffic-drain requirements in ADR 0005 still apply. Refresh delivery stays disabled
until Phase 7 and editorial review drafts remain inactive.

Stage 4.9 adds distributed rate limits and the planned public-only CORS matcher.
Stage 4.10 measures the 100k-row performance targets; these correctness tests do
not establish HTTP p95. Hosted acceptance and final phase sign-off remain pending.
