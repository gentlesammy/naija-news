# Phase 3 Stage 3.4 — Clustering proposals

Date: 2026-11-05. This stage adds read-only candidate selection and scoring in
`backend/app/services/clustering.py`. Atomic assignment, cluster aggregates,
decision/review persistence, and advisory locking remain Stage 3.5. Pipeline
activation remains Stage 3.8. No migration, API contract, dependency, or environment
variable changes are required.

## Interface and eligibility

`propose_cluster(ClusteringInput(...))` returns a frozen `ClusterProposal` with
`action` (`join`, `suggest`, or `new`), the best `ScoredCandidate` when present,
and the number of eligible candidates considered. The candidate includes both
article and cluster IDs, actual PostgreSQL trigram similarity, active-tag Jaccard,
and weighted score. A `new` proposal can still carry a below-band best candidate
for diagnostics; consumers must branch on `action`.

`propose_for_entry(entry, classification, *, publisher_id, feed_id, ...)`
translates shared Stage 3/5 values. The first ordered classification category is
the incoming primary category. The candidate primary category is its cluster's
`primary_category_id`. Shared secondary categories alone are insufficient. Hold
flags from either value force held eligibility even when the caller passes
`visibility="visible"`.

Publication timestamps must be timezone-aware. Incoming articles must be visible,
nonduplicate, and belong to an active feed and its active publisher. Candidates
must also be publicly eligible, belong to another publisher, fall within the
inclusive publication window of ±36 hours, and belong to an unlocked cluster.
They need the same primary category or at least two shared active tags. Inactive
tags are removed from both intersection and union. Empty unions have Jaccard 0.

## Scoring and query shape

Current defaults join at **0.30**, suggest at **0.25 <= score < 0.30**, and
otherwise propose a new cluster. Selection used development only: the original
0.45 threshold gave precision 1.0 (27/27) but recall 0.36 (27/75). On a fixed
threshold grid, 0.30 was the highest tested threshold satisfying both gates:
precision **0.9483 (55/58)** and recall **0.7333 (55/75)**. At 0.325 recall fell
to 0.6667; 0.25 improved recall to 0.9733 but reduced precision to 0.9125.
Weights, labels, categories, tag inputs, and publication windows were unchanged.
The suggestion threshold was lowered with the join threshold to preserve an
ordered review band. Suggestion volume/precision has no separate acceptance gate.

The score is `0.6 * title_similarity + 0.4 * tag_jaccard`. Weighted sums are rounded
to 12 decimal places to avoid insignificant arithmetic noise at a threshold.
Equal scores prefer the lowest article ID, independent of query ordering and
batch size. The query streams scalar rows in batches of 500 and retains only the
best candidate; it applies no top-N limit before scoring.

An indexed publication window narrows article rows. A correlated lateral query
counts their active tags and shared tags through the article-tag primary key.
This avoids a per-candidate application query and does not load ORM article/tag
collections. The source and incoming active tags require at most two additional
queries. All inputs remain bound SQL parameters.

The query deliberately avoids a default pg_trgm `%` prefilter. Its default
similarity threshold is 0.3, while weighted tag overlap can make a lower-title
similarity candidate a valid suggestion or join. Applying that filter would lose
eligible matches. The existing trigram index is retained for other consumers;
this query uses PostgreSQL's actual `similarity` function after eligibility
filtering. See the [PostgreSQL 16 pg_trgm documentation](https://www.postgresql.org/docs/16/pgtrgm.html).

Settings live in `config.py`, with startup validation for finite nonnegative
weights summing to one, ordered thresholds, positive time windows/half-life,
and a bounded integer batch size. The six-hour score half-life is reserved for
Stage 3.5 aggregate scoring; it is not applied to headline-match similarity.

## Transaction boundary

Proposal reads run under `no_autoflush`. They do not commit, mutate links or
clusters, write decisions/review items, enqueue tasks, or reserve membership.
They can see the owning transaction's explicitly flushed changes. Stage 3.5 must
acquire its fixed transaction-scoped PostgreSQL advisory lock **before** calling
the proposer and retain it through eligibility rechecks, assignment, and commit.
Existing locked membership must be preserved by that assignment service; the
proposer only excludes locked targets.

## Fixture scope

The [fixture documentation](../backend/tests/fixtures/clustering/README.md)
records provenance, timestamp precision, offline reproduction, SHA-256 guards,
label assumptions, split construction, and archive sources. There are 300 real
headline pairs, split into 200 development and 100 article/event-disjoint holdout
pairs. Evaluation inserts the candidate and calls the real PostgreSQL proposer,
including all candidate exclusions; only `join` is a predicted match.

These are first-pass labels and preclassified component inputs, not independent
editorial adjudication or an end-to-end production-tagging benchmark. A single
feed snapshot and repeated articles within each split limit generalization.
The active seed dictionary and D18 review drafts are unchanged.

The first holdout run reported precision/recall 0.8571 (12 TP, 2 FP, 2 FN).
Inspection found that the fixture incorrectly gave every publisher a Top Stories
primary category. The checked-in publisher seeds actually give BusinessDay and
Nairametrics Business defaults. The fixture now derives categories from those
seeds and asserts the relationship; no event label, pair selection, weight,
threshold, or time window changed after the first held-out run. The unrelated
ThisDay Lagos profile/Nairametrics event pair consequently lacks either the same
primary category or two shared tags and is correctly excluded. The original
holdout is now an exposed regression set, not a newly blind evaluation. Future
parameter tuning requires fresh independent evaluation data.

## Verification

| Split | Pairs | TP | FP | FN | TN | Precision | Recall |
|---|---|---|---|---|---|---|---|
| Development | 200 | 55 | 3 | 20 | 122 | 0.9483 | 0.7333 |
| Holdout regression, corrected metadata | 100 | 12 | 1 | 2 | 85 | 0.9231 | 0.8571 |

Both splits pass precision >= 0.9 and recall >= 0.7. The remaining held-out false
merge is h0053/h0088: judicial retirements versus a telecom lawsuit, sharing only
the broad court topic. Missed held-out matches h0043/h0164 and h0090/h0164 cover
different reactions to the Obi convoy attack with little literal overlap. The
three development false merges involve the Sokoto rally article h0100 versus
ADC court reactions. These known errors remain labelled and scored; no labels
were changed to clear the gate.

Unit tests cover exact scoring thresholds, configuration
validation, and naive timestamps. PostgreSQL regressions cover window boundaries,
visibility/active/lock/duplicate/publisher exclusions, primary-category and tag
alternatives, empty unions, grey-zone scores, deterministic ties, no autoflush,
hold propagation, and a better candidate arriving in a later streamed batch.

The plan regression profiles the actual bound candidate SELECT with
`EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` over 6,020 synthetic rows, of which 20
fall inside the time window. It checks candidate completeness and use of the
existing publication and article-tag indexes. This is a selective-window query
shape check, not a production capacity or latency guarantee.

The development run observed 20 eligible rows in **6.638 ms**, using
`ix_articles_published_at_id`, `pk_article_tags`, `ix_feeds_publisher_id`,
`pk_publishers`, and `pk_story_clusters`. Regression assertions check completeness
and the first two indexes; timing is recorded without a machine-dependent limit.
The offline builder reproduced `labelled.yaml` byte for byte.

The full isolated backend suite passed **302 tests**, including **93 integration
tests**, with zero skips in **153.55 s**. Existing migration round-trip coverage
also passed; its 24 `get_engine()` deprecation warnings are unchanged. The runner
removed its disposable PostgreSQL/Redis services and network afterward.

Ruff lint/format pass for 107 backend files, strict mypy passes for **55
application files**, and all **six import contracts** pass. Bandit and the pinned
backend dependency audit pass, with no known dependency vulnerabilities reported.
Frontend lint, types, formatting, both tests, and the production build pass. Its
configured high-severity audit threshold passes, with one existing moderate
advisory still reported.

Hosted CI and a fresh Git-history secret scan were not run. The current workflow
does not provision integration services, so its normal pytest invocation skips
integration cases; Stage 3.9 remains responsible for enabling these quality gates
in hosted CI. This stage's integration evidence comes from the disposable local
runner, not a claim of completed Phase 3 CI wiring.
