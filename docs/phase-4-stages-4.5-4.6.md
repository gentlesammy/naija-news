# Stages 4.5–4.6: Ranked stories and accurate polling

Date: 2026-11-10. Local implementation and verification complete.
Hosted CI, phase sign-off, and D18 activation remain deferred by the owner.

## Delivered behavior

| Endpoint | Behavior |
|---|---|
| GET /api/v1/stories | SQL-ranked eligible stories with same-member category/tag filters, frozen snapshot order/scores, current leads/counts, and three other outlets |
| GET /api/v1/stories/{id} | Current public story with bounded chronological coverage, story-bound cursors, and valid locked-lead preservation |
| GET /api/v1/updates?since=initial | Current signed baseline and zero new_count |
| GET /api/v1/updates?since=<version> | Currently public first arrivals after the supplied boundary, plus the new observation version |

Lists default to 20 with a maximum of 100. Story ranking snapshots expire after
60 seconds; coverage cursors expire fifteen minutes after their first page.
Article pages supply a compatible meta.updates_version with a 24-hour lifetime.
Current eligibility is always reapplied. A hidden member cannot be disclosed by
an old snapshot. Scores remain fixed while live counts may change; a fresh first
page obtains the current ranking. Both filters must match the same eligible member,
but rank and counts include all public coverage of the matching story.

[ADR 0006](adr/0006-story-ranking-and-update-polling.md) records filter semantics,
snapshot resource limits, error behavior, and the one-statement polling protocol.
The public OpenAPI and generated frontend types include all three operations.

## Client examples

```bash
curl 'http://localhost:5000/api/v1/stories?category=politics&limit=20'
curl 'http://localhost:5000/api/v1/stories/1?limit=50'
curl 'http://localhost:5000/api/v1/updates?since=initial'
# Pass data.version from a poll, or meta.updates_version from an article page:
curl --get 'http://localhost:5000/api/v1/updates' --data-urlencode 'since=<version>'
```

An initial or unchanged poll returns this envelope, with an actual signed token
in place of the placeholder:

```json
{"data":{"version":"<signed version>","new_count":0},"meta":{}}
```

After three qualifying commits it returns new_count 3 and a new version. Repeating
that new version returns zero until another eligible first arrival commits. All
polling responses carry Cache-Control: no-store. A bad, expired, or reset version
returns HTTP 400 problem+json with code invalid_update_version and instructions to
restart with since=initial. Missing or invalid query arguments return 422.

## Verification

| Check | Result |
|---|---|
| Mandatory Python 3.12/PostgreSQL 16/Redis 7 suite | **642 passed**, including **232 integration tests**, no skips; **330.03 seconds** |
| New cases | 16 integration and 27 unit cases; existing independent-writer test extended to poll across commit boundaries |
| Focused story/arrival/discovery run | 33 passed in 44.85 seconds |
| Unit/API cases included in the full suite | 410 passed |
| Ruff lint / format | Passed; 167 Python files formatted |
| Strict mypy | Passed on 90 application files |
| Import boundaries | All six contracts kept |
| Bandit | Passed |
| Public contracts | OpenAPI and frontend types regenerated; explicit deterministic regeneration and cold/repeated factory contract tests pass |
| Frontend | Lint, strict types, formatting, both tests, and production build pass |
| Dependency audits | Backend: no known vulnerabilities; local project is not on PyPI. Frontend: required high-severity threshold passes; one existing moderate advisory remains |
| Secret scans | Complete Git history (16 commits) and tracked/untracked change contents: no leaks found |

The 34 warnings are existing Flask-Migrate get_engine deprecations. Tests use
disposable services and mocked publisher HTTP, never development data or live
publisher requests. Host Python 3.14 static/focused checks supplement the full
Python 3.12 container run. Hosted CI was not run, as previously deferred.

The new tests cover distinct outlet counts; the five-outlet ranking example;
future, six-hour, extreme-old and subnormal decay; ties and UTC epoch boundaries;
membership changes during ranked traversal; same-member filters; 125-member
coverage with changing page sizes; locked-lead fallback without persistence;
wrong-story cursors; zero-public stories; and Redis availability boundaries.

Polling tests cover backdated articles, deletions/retention semantics, hidden and
inactive sources, first approval, re-enabling, metadata-only edits, allocation
rollback, missing publication dates, generation resets, malformed/expired/future
versions, domain-separated signatures, strict query errors, and no-store headers.
The independent-writer regression now polls while a writer is uncommitted and
again after both serialized transactions commit. Another test enforces exactly
one read-only SQL statement and no commit; invalid tokens reach no SQL.

Critical story/polling cases are required by tests/phase3_gates.py alongside all
existing ingestion, arrival, migration, quality, and cross-process delivery gates.

## Reproduce and operate

```powershell
./infra/scripts/test-backend.ps1
./infra/scripts/test-backend.ps1 -PytestArgs @('tests/integration/test_stories_and_updates.py', 'tests/integration/test_public_arrivals.py', 'tests/integration/test_public_endpoints.py', '-q')
```

No schema change or new dependency is introduced. Existing deployments still need
**c430001** before running the current API/workers. Restore and generation rotation
requirements from ADR 0005 continue to apply. The shared snapshot helper preserves
reference discovery behavior and bounds; Redis Lua byte accounting avoids copying
all stored payloads just to measure their lengths.

Response caching, ETags/304, and distributed rate limits/CORS changes remain
Stages 4.7–4.9. Performance measurements, including updates HTTP p95 below 20 ms,
remain Stage 4.10; no performance acceptance is claimed. The frontend remains a
health shell. Editorial review drafts stay inactive and refresh delivery stays
disabled until the later frontend receiver exists.
