# Phase 3 Stage 3.5 — Atomic classified saves

Date: 2026-11-06. Stage 3.5 adds transactional classified article persistence,
automatic cluster assignment, aggregate maintenance, and ingestion review writes.
No schema, API, dependency, or environment-variable changes are required.

## Entry point and activation

`services.articles.save_article(entry, feed, *, classification=None,
fetched_at=None, reference_time=None)` remains exported through
`ingestion.stages.save`. An explicit `ClassificationResult` enables the Stage 3.4
proposer. `None` preserves singleton assignment and the default feed-category
link for existing callers. The current feed orchestrator does not yet call
Stage 5; full activation remains Stage 3.8.

The service owns the outer commit/rollback for one article. Call it with a clean
owning session, not within another service's savepoint. Unrelated pending writes
must be completed before calling it. Story/review/image/observation helpers do
not independently commit. Timestamp inputs must be timezone-aware.

## Transaction and lock ordering

1. Require PostgreSQL READ COMMITTED isolation. Acquire the fixed transaction
   advisory key `0x4E41494A41535452` before any candidate read, outside the entry
   savepoint. Hold it through the owning commit or rollback.
2. Protect the source feed/publisher with shared row locks. Check for an existing
   feed/GUID or URL article while holding the advisory lock.
3. Inside the entry savepoint, choose a target or flush a new cluster with a null
   lead. A proposed join locks and refreshes the target cluster and rechecks the
   candidate's public eligibility with shared article/feed/publisher locks.
4. Register/reuse a pending image, then flush the article with its non-null cluster
   FK. Persist category/tag provenance, flags, article review, and daily unmapped
   observations. Flush links before recomputing aggregates and review conditions.
5. Release the savepoint and commit the outer transaction. Failure rolls back
   entry writes, aggregate updates, and the outer transaction, leaving the session
   reusable. Savepoint release alone is not a successful article save.

Every future mutation affecting cluster membership or public eligibility must
follow the same advisory-lock ordering; this is a cooperative locking contract.
No HTTP or task dispatch occurs while holding it. Cache intent registration and
after-commit delivery remain Stages 3.6–3.7.

PostgreSQL transaction locks release at transaction end, while savepoint release
does not commit the outer transaction. See [PostgreSQL advisory locks](https://www.postgresql.org/docs/16/explicit-locking.html#ADVISORY-LOCKS)
and [SQLAlchemy savepoints](https://docs.sqlalchemy.org/en/20/orm/session_transaction.html#using-savepoint).

## Duplicate and image races

Normal concurrent workers serialize before checking existing articles. Known
duplicates return `SaveResult(saved=False, article=existing)` without creating
another image, cluster, flag, review, or link. Post-check database conflicts are
recovered only for psycopg unique violations naming `uq_articles_url_hash` or
`uq_articles_feed_id_guid`, and only when the corresponding existing row is found.
Foreign-key, image, association, and unexpected integrity errors propagate after
rollback; they are not counted as duplicates.

Pending images use PostgreSQL `ON CONFLICT DO NOTHING` on their source URL hash,
then read the existing ID if another writer won. Shared image status is preserved.
This only registers metadata; Phase 6 owns image fetching/processing/dispatch.
Duplicate classification/category merges remain Stage 3.8, including the agreed
race merge policy. This stage preserves existing assignments on duplicate return.

## Public aggregates and editorial choices

`stories.recompute_cluster(id, reference_time=...)` runs under the caller's
assignment lock and row-locks the cluster. It counts visible, nonduplicate
articles with active, consistent feeds/publishers. It updates eligible article
count, distinct publisher count, earliest/latest publication times, primary
category, lead, and score, without changing membership.

Category frequency is measured across eligible article-category links; ties use
`(sort_order, slug, id)`. Lead quality prefers an image record, then nonblank
summary, then earliest `(published_at, id)`. A locked cluster keeps a still-eligible
manual lead; a deleted/ineligible lead is repaired. Automatic assignment never
adds to a locked cluster.

Held/inactive singletons have zero public counts/score and null lead/category.
When an existing cluster loses all eligible members, its internal timestamps and
physical membership remain, while public fields become empty. Phase 4 must omit
such stories and must not expose their stored headlines through a public lead.

The stored score is `publisher_count ** 0.8 * 2 ** (-age_hours / half_life)` with
nonnegative age and the existing six-hour configured half-life. Tests inject the
reference time. Phase 4 must recompute current decay for reads/ranking; a stored
score does not age on its own.

## Classification, observations, and review writes

Category/tag links preserve supplied provenance; duplicate selections of one ID
collapse and manual provenance wins. Stage 3 and classification flags are unioned
without duplicates. Hold flags from either input create held visibility and an
article review. Open reviews are upserted on the existing partial unique index;
resolved/dismissed history remains separate.

Unmapped observations use the existing unique article/label/UTC-day buckets,
normalized/truncated 100-character labels, and 500-character headline samples.
They are written in the article transaction. Replay does not increment them.
Retention maintenance for these buckets remains Stage 3.8.

Grey-zone saves create a singleton and one open suggestion with bounded scalar
details, canonical pair order, candidate ID, and score. Existing distinct decisions
suppress suggestions, including legacy reversed pairs. More than 15 physical
members or a publication span over 48 hours raises one open large-cluster review.
No admin route, decision-making UI, or automatic merge/split workflow is added.

## Verification

The complete isolated backend suite passed **334 tests**, including **119
integration tests**, with zero skips in **449.70 s**. Migration round trips and
the unchanged clustering quality gate passed. The 24 existing migration
`get_engine()` deprecation warnings remain. Disposable test services and their
network were removed after the run.

Ruff lint/format pass on **111 backend files**, strict mypy passes on **57
application files**, and all **six import contracts** pass. Bandit and the pinned
backend dependency audit pass with no known dependency vulnerabilities reported.
Frontend lint, types, formatting, both tests, and the production build pass. Its
configured high-severity audit threshold passes with the existing one moderate
advisory still reported. Hosted CI and a fresh Git-history secret scan were not
run; hosted integration provisioning remains Stage 3.9.

Run from the repository root using disposable services:

```powershell
./infra/scripts/test-backend.ps1 -PytestArgs @('tests/integration/test_atomic_assignment.py', 'tests/unit/test_story_score.py')
./infra/scripts/test-backend.ps1
```

The 26 new assignment integration cases and six score/validation unit cases cover
the transaction contract. Two-connection tests use separate Flask app contexts
and distinct PostgreSQL backend PIDs. The first writer confirms actual database
lock ownership before the second requests it; a bounded observer query verifies
the second writer is blocked before releasing the first. This handshake does not
assume Python thread scheduling order. Both related-article and identical-article
races are covered without arbitrary sleeps.

Additional cases force real URL and GUID uniqueness violations after a missed
precheck, reject unexpected image uniqueness and tag-FK failures as duplicates,
and verify complete rollback after links, aggregate/review writes, or outer-commit
failure. Tests check that the next entry can use the same session, shared pending
images remain single records, provenance is preserved, review details are bounded,
and exact count/span boundaries do not raise reviews prematurely.

The existing Stage 3.4 precision/recall fixture is unchanged; its documented
first-pass labels, preclassified inputs, and exposed holdout limitations remain.
Hosted integration CI is still Stage 3.9, and the Next.js receiver is still Phase 7.
