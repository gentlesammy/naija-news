# Stage 4.0 implementation evidence

Date: 2026-11-10. Branch: feat/phase-4-prerequisites.

## Implemented

The save service repeats the shared publisher/content-hash rule while holding the
transaction assignment lock, after GUID/URL lookup. Content-only duplicates skip
classification, images, reviews, aggregates, and refresh intent. Short/generic
headlines, different publishers, and inclusive +/-72-hour boundaries retain their
existing behavior. Late URL collisions preserve metadata merge/uniqueness recovery.
No database migration is needed for this fix.

The synchronized two-feed full-pipeline test failed before the fix: two articles
were saved instead of one. After the initial fix it passed. The strict integration
gate now requires this regression by name. Nine additional integration cases test
boundaries, exclusions, and absence of side effects. Older large-cluster and
30-commit refresh fixtures now use distinct reports instead of duplicate headlines;
their original aggregate/dispatch assertions are preserved.

## Corpus portability

Committed/working LF corpus digest:
`d83d610d104a191d434bccf388eb3eb4b9c325ef2d25db444263b4c7081606ba`.
Windows Git archive conversion produced CRLF digest
`7f010c4abe827874054fa76265f1d6bf19303b02c8a0bdc651181dd487b76211`.
The new .gitattributes pins this corpus to LF. Archive verification with
--worktree-attributes preserves the original bytes/digest. No corpus content,
recorded digest, labels, splits, or thresholds changed. This corrects the earlier
Stage 4.1 inference that the recorded digest itself needed correction.

## Contracts and owner decisions

[ADR 0004](adr/0004-public-read-consistency.md) and the
[contract report](phase-4-read-contracts.md) settle all Stage 4.0 read decisions and
identify future migration/codec/storage requirements. Article metadata now declares
the agreed updates_version field. Future mechanisms are not claimed implemented.

Owner decisions: keep D18 drafts inactive and defer activation; postpone remote
setup and hosted CI. Hosted phase acceptance remains unclaimed.

## Verification

- Before fix: synchronized race fails as expected (2 new articles instead of 1).
- Initial focused run: 47 passed, 4 failed. These exposed duplicate fixture
  headlines and late URL precedence; corrections are now saved.
- Final database-free suite: 366 passed, 183 integration cases deselected.
- Corpus archive byte/digest check with new attributes: passed.
- Final static checks: Ruff lint/format pass (141 files), strict mypy passes on 72 application files, and all six import contracts pass.
- Final full integration run: blocked because Docker Desktop was manually paused;
  user asked to unpause. Historical Stage 4.1's 539 tests are not fresh evidence here.
- Hosted CI: explicitly deferred by owner.

Local code/contracts are implemented. Final integration verification is required
before declaring Stage 4.0 fully verified or phase acceptance complete.

- Contract examples: all 11 success/problem pairs validate against Marshmallow.
- Bandit application scan: passed.
- Public OpenAPI and frontend types: regenerated; no production news routes are advertised.
- Git whitespace check: passed.

## Verification completed with Stage 4.2

The Docker blocker is resolved. The mandatory final run passed **560 tests,
including 194 integration tests, with no skips** on 2026-11-10. This verifies the
Stage 4.0 corrections alongside the new public projections. The existing spawned
worker startup fixture was stabilized without changing its refresh assertions;
[Stage 4.2 evidence](phase-4-stage-4.2.md) records the initial timeout and final run.
Local implementation/verification is complete. Hosted CI and final phase acceptance
remain deferred; D18 activation stays inactive per the owner's decision.
