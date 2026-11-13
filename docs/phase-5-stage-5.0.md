# Stage 5.0 — Search baseline and contract decisions

Date: 2026-11-13. Scope: Stage 5.0 only. Baseline commit:
`c8110f3df71b03e844381fb208f592bffc2a23a5`, branch
`feat/phase-4-prerequisites`. No Git remote is configured.

## Deliverables and phase-entry disposition

[ADR 0010](adr/0010-search-contracts.md) settles the search inputs, errors,
normalization, matching/ranking, bounded traversal, autocomplete, quotas,
cache/freshness/resource limits and performance workload. These decisions are
selected for future local implementation; no search route, schema, migration,
dependency or generated OpenAPI/type artifact changes in this stage.

The owner's current instruction explicitly requests Stage 5.0 implementation.
Record that as authorization for baseline/contract work only. Phase 4 acceptance
and sign-off are still pending. Architecture §15 and ADR 0009's phase-entry rule
remain applicable before Stage 5.1 or other dependent application implementation:
obtain Phase 4 sign-off or an explicit owner instruction to proceed under the
named outstanding gates. The hosted-CI deferral does not waive performance or
authorize us to mark earlier phases accepted. No further approval is needed to
complete this authorized Stage 5.0 work.

| Gate | Disposition |
|---|---|
| Stage 5.0 baseline and contract work | Authorized by the current request |
| Phase 4 implementation | Delivered locally in baseline commit c8110f3 |
| Phase 4 deterministic acceptance | Historical 784 tests / 315 integration; fresh baseline recorded below |
| Phase 4 performance | Failed; unchanged and unwaived |
| Phase 3/4 owner sign-off | Pending; not inferred from the request for Stage 5.0 |
| GitHub remote and hosted CI | Not configured/run; explicitly owner-deferred |
| Dependent Phase 5 implementation | Entry gate retained; not part of this request |
| D18 dictionary activation | Deferred; review drafts remain inactive |
| Revalidation delivery | Disabled until Phase 7 receiver and external internal-path denial |

Phase 4's final retained benchmark has `targets_passed=false`: cold first-page
article p95 109.67/302.22 ms at concurrency 1/4 (target <100), and quiet polling
23.82/63.20 ms (target <20). The full matrix and raw failures remain in
[Phase 4 verification](phase-4-verification.md) and its linked evidence. Stage 5.0
does not rerun, optimize or reinterpret those timings.

## Inspected starting point

- Reviewed README, AGENTS, architecture and milestone5_plan before implementation.
- Alembic reports the single repository head `c410001`, after `c430001`; the
  isolated baseline runner applies the full chain. No migration is applied to
  development data by this stage.
- Article models lack a search vector; only the clustering title trigram index
  exists. Publisher query schemas currently accept paging only, with no `q`.
- The PostgreSQL init script declares pg_trgm/unaccent, but existing volumes need
  migration-time extension checks. Stage 5.1 owns that implementation.
- The exact public CORS/rate matcher excludes `/search`. Stage 5.5 must register
  protection and route together, including the dedicated shared search budget.
- Existing public snapshots cap at 100,000 items, 8 MiB per snapshot, 128 live
  snapshots and 64 MiB total, with a 60-second lifetime. Keep those limits.
- Response cache entries cap at 4 MiB but have no aggregate cap. ADR 0010 defines
  bounded search-only admission for Stage 5.7 rather than assuming such a bound
  already exists. Search uses public article fields with PageMetaSchema, not
  ArticleListSchema's required chronological updates_version metadata.

## Contract decision map

| Stage 5.0 decision | Selected outcome in ADR 0010 | Implementation stage |
|---|---|---|
| Query text | NFC trim/length, versioned SQL accent fold, preserve web syntax | 5.1–5.3 |
| Error precedence | Structural 422, query 400, cursor 400, semantic query 400, filter 404 | 5.2, 5.5 |
| Degenerate queries | Reject empty or unbounded indexable query trees | 5.3 |
| Ranking | Weighted ts_rank_cd, six-hour half-life, five-second epoch, stable ties | 5.3 |
| Paging | Complete bounded ID snapshots, 60-second expiry, live materialization checks | 5.4 |
| Public shape | ArticleView + page metadata, no relevance score or polling baseline | 5.2, 5.5 |
| Filters | Category AND publisher before scoring; existing public eligibility | 5.3 |
| Autocomplete | Exact/prefix first, fuzzy only without prefix matches, threshold >0.30 | 5.6 |
| Protection | Additional shared 30/minute query budget plus existing 120/minute news budget | 5.5–5.6 |
| Freshness/resources | Epoch-bound search freshness, bounded query cache and 2s cumulative SQL budget | 5.3–5.7 |
| Acceptance workload | Eight search scenarios, cold/warm, concurrency 1/4, p95 <150 ms | 5.9 |

The ADR includes target first/continuation/empty/accent/phrase requests, invalid
and expired query/cursor problems, and dependency-failure behavior. They are
implementation contracts, not live endpoint examples verified by this stage.

## Fresh baseline verification

The full mandatory suite uses the existing backend dev image and standalone
`docker-compose.test.yml`, unique project `naijanews-test-b9d8a405414d`, disposable
PostgreSQL/Redis and temporary credentials. It never shares development volumes
or test URLs. The runner performs cleanup afterward.

```powershell
./infra/scripts/test-backend.ps1 -PytestArgs @('--require-integration', '--phase3-evidence-dir=test-results/phase500-baseline', '--junitxml=test-results/phase500-baseline/all.xml', '-o', 'junit_family=xunit1', '-q', '--tb=short', '--show-capture=no')
```

Results are recorded after execution in
[baseline.json](evidence/phase5/stage500-baseline.json). Raw JUnit and acceptance/
quality/cross-process evidence are retained under ignored
`backend/test-results/phase500-baseline/`. A baseline pass demonstrates existing
behavior only; it is not a test of the unimplemented search contract.

The fresh mandatory run passed **784 tests, including 315 integration cases**, no
skips/xfails, exit 0 in **725.65 seconds**. All 14 Phase 4 requirement groups passed
while retaining mandatory Phase 3 cases. The runner cleaned up its disposable
containers and network. The 40 existing warnings are Flask-Migrate `get_engine()`
deprecations. The tracked [acceptance report](evidence/phase5/stage500-acceptance.json)
retains concrete case outcomes; the baseline summary includes raw-artifact hashes.

Documentation checks verify local links, stage numbering, JSON examples and
whitespace. Existing static/type/import checks are recorded with the baseline.
`docker compose run --rm --no-deps api sh -c 'ruff check . && ruff format --check . && python -m mypy app && lint-imports'`
passed: Ruff lint/format on 189 files, strict mypy on 95 application files, and
all six import contracts (zero broken).
No application/schema changes require OpenAPI or frontend regeneration here.
Frontend build/audits, secret scanning and performance are not rerun for this
documentation stage; their prior results remain historical. Hosted checks are
not run because no remote/hosted CI is configured.

Read-only PostgreSQL expression probes (`BEGIN READ ONLY` followed by ROLLBACK,
without application-table reads or writes) also confirmed:

| Expression | Observed result |
|---|---|
| NFKD + combining-mark removal + unaccent on `Ọ̀yọ́` | `Oyo` |
| `querytree(websearch_to_tsquery('simple', '-Tinubu'))` | `T` (unbounded) |
| Same check for `Tinubu OR -Oyo` | `T` (unbounded OR branch) |
| `numnode` for `!!!` | 0 |
| Indexable tree for `"fuel subsidy" -petrol` | `'fuel' <-> 'subsidy'` |
| Weight A versus B `ts_rank_cd`, same single term | 1.0 versus 0.4 |

These probes validate selected expressions against the installed PostgreSQL,
not the future immutable generated-column wrapper or a migration. Their first
invocation failed from Windows native argument quoting; the corrected read-only
invocation completed with exit 0. Stage 5.1 still owns generated-column and
migration tests on disposable services.

## Next implementation boundary

Stage 5.1 should add a reviewed reversible migration after the actual current
head, proving generated-expression compatibility and normalization on real
PostgreSQL. Stage 5.2 defines the query schemas/errors; neither is implemented
by this report. Keep all new routes protected from first registration and keep
the Phase 3/4 mandatory gates intact as later stages add tests.
