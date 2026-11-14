# Phase 6 verification

Date: 2026-11-14. Base: `95dd9b0` plus the Phase 6 implementation working tree.
See [baseline](phase-6-stage-6.0.md) and [consumer/operator handoff](phase-6-handoff.md).

## Scope and execution

The owner authorized implementation of all Milestone 6 stages with category letter
icons replacing publisher imagery. This is not earlier-phase sign-off. No live data
migration, AWS operation, remote configuration or push was performed.

- Publisher-image adapter/entry/persistence paths are removed, as are model/FK usage,
  lead image preferences, orphan-image queries and dormant media queue subscriptions.
- c650001 drops legacy image schema after c510001; populated round-trip coverage
  checks article/category/search preservation and honest schema-only downgrade.
- Public v1 image remains null. OpenAPI/types are regenerated; story icons use the
  exposed lead category, without introducing a primary-category API field.
- Category helper/component use generated types, shared Unicode fixtures and no
  client state/assets. Tests cover server escaping, accessible labels, fixed sizing,
  neutral fallback and calculated AA contrast across the palette.
- `stories reconcile-leads` is bounded, restartable, lock-ordered and commit-only
  for invalidation. Tests cover manual locks, idempotence, rollback, caller ownership,
  batch continuation and unchanged arrival counters.
- Mandatory Phase 6 requirements extend the existing Phase 3/4/5 gate, preserving
  required parameter variants and rejecting skipped/xfail integration cases.

## Checks

| Check | Actual result |
|---|---|
| Full required backend suite | 1,120 passed, including 552 integration cases; zero failures/errors/skips/xfails; 62 existing Flask-Migrate deprecation warnings; 1007.70 s console / 1007.380 s JUnit |
| Final current required collection | 1,121 cases collected successfully with --require-integration |
| Final retirement module | Five passed, including the additional bounded rollback case; eight migration deprecation warnings; 16.03 s |
| Current requirement coverage | All 14 Phase 4, seven Phase 5 and four Phase 6 groups covered by successful executions; 553 distinct integration cases across the two runs |
| Backend static/security checks | Ruff lint and format (212 files), strict mypy (103 app files), six import contracts (396 dependencies), Bandit passed |
| Frontend correctness/build | 20 tests passed; ESLint, strict TypeScript, Prettier and production Next build passed; host Node 24.19.0 |
| Contract regeneration | Repeated OpenAPI and frontend type exports byte-identical; actual HTTP validation remains mandatory |
| Backend requirements audit | 42 pinned packages checked, no known vulnerabilities |
| Frontend dependency audit | 605 dependencies; one pre-existing moderate minimatch advisory GHSA-g3hv-75wg-m249; zero high/critical; pnpm returned exit 1, so a clean aggregate audit/CI pass is not claimed |
| Secret scanning | Gitleaks: 30 commits / 8.85 MB and changed/new source plus decompressed evidence / 1.56 MB; no leaks; network disabled and repository mounted read-only |
| Browser visual/zoom review | Pending due to Windows browser sandbox startup failure |
| Hosted CI / owner sign-off | Not run / pending; no configured remote |

The extra rollback case was added after the full run collected its tests. The final
standalone project first checked the entire current mandatory collection, then ran
the five-case retirement module. The full suite was not rerun a second time. The
[current coverage ledger](evidence/phase6/current-requirement-coverage.json) matches
every current required variant to actual successful case outcomes and identifies
which execution supplied it. Original per-run evidence remains unchanged.

Compressed [full JUnit](evidence/phase6/full-suite/all.xml.gz), original Phase 4/5/6
ledgers, quality artifacts and cross-process proof are under `evidence/phase6/full-suite/`.
The [final module JUnit](evidence/phase6/phase6-final-retirement.xml.gz),
[required collection log](evidence/phase6/phase6-final-collection.log.gz),
[frontend tests](evidence/phase6/frontend-tests.json), dependency audits and secret
scan reports are retained alongside them. The [verification manifest](evidence/phase6/verification-manifest.json) records source
and artifact hashes; evidence bytes are protected from Git line-ending conversion.

The full command was `./infra/scripts/test-backend.ps1 -PytestArgs
@('--require-integration', '--phase3-evidence-dir=test-results/phase6',
'--junitxml=test-results/phase6/all.xml', '-o', 'junit_family=xunit1', '--tb=short',
'--log-cli-level=WARNING', '--show-capture=no')`. Final follow-up used the same
standalone Compose file and temporary credentials in one fresh unique project:
`backend-test --require-integration --collect-only -q`, then
`backend-test tests/integration/test_image_retirement.py --junitxml=test-results/phase6-final-retirement.xml
-o junit_family=xunit1 -q --tb=short`. Both disposable projects were removed.

Frontend checks used frozen installation, lint/typecheck/format, `pnpm --dir frontend
exec vitest run --reporter=json --outputFile=../docs/evidence/phase6/frontend-tests.json`,
then build and audit. No dependency pins changed. Backend audit used existing pip's
Windows trust-store adapter; pnpm used exported existing Windows server-auth ROOT
certificates through NODE_EXTRA_CA_CERTS. TLS verification remained enabled. Root
certificates stayed in ignored test results and were not committed.

## Retained failures and limits

The initial three image-retirement unit regressions failed before implementation;
all three passed after extraction/transport removal. Two host feedparser warnings
are deprecations in the existing dependency on the newer host interpreter.

The first focused isolated run passed 40/43 cases. Its failures were test-fixture
issues, corrected before the full run:

1. A fixed November 6 Python clock conflicted with the real Redis clock, refusing
   search snapshot admission. The test now retains historical feed image markup but
   supplies current publication dates and uses real clocks.
2. A title assertion omitted the existing factory's ID suffix; it now compares the
   actual pre-migration title to prove exact preservation.
3. A race test's positional count still assumed an image table; it now verifies
   article/story/category-link counts for both distinct and duplicate variants.

An initial follow-up wrapper stopped on normal Alembic stderr because PowerShell
treated redirected native stderr as terminating. Its disposable project was removed;
the corrected wrapper checked the native exit code and completed successfully.
Initial audit attempts failed certificate verification. Using the existing trusted
Windows roots completed both audits without disabling HTTPS verification. The
frontend's existing moderate advisory remains a dependency follow-up; no new
dependency or media SDK was introduced. Earlier base-image pip findings remain
the separate follow-up recorded in Phase 5; this requirements audit does not assess
the installed base-image toolchain.

The Browser plugin failed before it could connect, first timing out and then reporting
Windows sandbox `helper_sandbox_lock_failed` / access denied. No browser visual pass
is claimed. The [SSR preview](evidence/phase6/category-icons.html) is generated from
the actual component for owner visual/zoom review.

No 100k timing run is claimed for this phase. Lead SQL removes an image preference
without adding a join or changing the bounded read shape; prior mandatory cache,
navigation, quality and query-count gates remain. Phase 4/5 failed performance targets
remain unwaived. Hosted CI and owner sign-off are pending independently of local
correctness, and no AWS media cleanup or production deployment is implied.
