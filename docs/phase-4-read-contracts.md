# Phase 4 public read contracts

Date: 2026-11-10. These are contracts for future endpoints, not implemented routes.

[ADR 0004](adr/0004-public-read-consistency.md) settles input/visibility rules,
chronological traversal boundaries, ranked/reference snapshots, update counting,
transactional ordering, cache dependencies, freshness, and rate/CORS policy.
It assigns migration, codec v2, snapshot storage, and count implementation to their
later stages. [ADR 0003](adr/0003-public-contract-foundations.md) remains the foundation.

## Endpoint examples

[Complete JSON examples](examples/phase-4-read-contracts.json) cover requests,
success envelopes, and problem bodies for every planned news endpoint, including
paginated story coverage and updates bootstrap/polling. Illustrative version values
are placeholders for future signed server values. Health retains its existing spec.
Article pages require updates_version metadata captured with the traversal watermark.

## Scenario acceptance contracts

| Scenario | Required result |
|---|---|
| 500 original articles with concurrent new/backdated inserts | Capture W; exclude arrivals >W and traverse the original eligible set once with strict timestamp/ID boundaries. |
| Equal timestamps | Descending ID breaks ties; continuation excludes the boundary tuple. |
| Hidden/deleted article or disabled source | Recheck live eligibility; omit immediately on materialization. |
| Writer A stalls after allocating N | Writer B cannot allocate N+1 before A commits/rolls back; readers see only committed watermarks. |
| Allocation rollback | Counter and assignment roll back together; no skipped committed arrival. |
| Story rank or reference names change | Retain immutable snapshot order and frozen story scores; serialize current eligible public metadata. |
| Missing/expired Redis snapshot | 400 invalid_cursor; require restart instead of reranking silently. |
| Snapshot store unavailable/full | 503 with Retry-After 5; never silently truncate. |
| Response cache unavailable | Bypass it; snapshot and rate-limit availability rules remain independent. |
| Redis reset while polling updates | PostgreSQL arrival state remains authoritative. |
| Expired/reset update version | 400 invalid_update_version; restart with since=initial. |
| First approval of held article | Allocate first public arrival and count it. |
| Metadata edits, reenabling, retention | No new arrival; count only surviving currently eligible arrivals. |
| Cache entry aged 59 seconds | Age 59 leaves at most one second freshness; 304 cannot renew original data age. |
| Limiter Redis unavailable | News requests return 503/Retry-After 5; probes stay exempt. |

These scenarios must become runtime acceptance tests in the stages implementing
their protocols. Stage 4.0 tests the ingestion prerequisite, not future read services.

## Owner decisions

D18: keep drafts inactive; defer activation. Remote setup/hosted CI: postpone until
later, as explicitly requested by the owner. Neither decision grants final phase sign-off.
