# Phase 3 Stages 3.2–3.3 — Category resolution and alias tagging

Date: 2026-11-05. Built on the Stage 3.1 working tree without committing or discarding that work.

## Implemented interfaces

`services.categories.resolve_categories(title, feed_labels, *, feed_id, publisher_id, default_category_id, existing_categories=())` loads the category catalog and relevant feed/publisher/global mappings in two queries. It returns `CategoryResolution`: ordered category assignments, additional flags, and normalized unmapped labels. Its pure counterpart, `select_categories`, accepts immutable rule values and runs without Flask or a database.

`services.tags.match_tags(title, summary=None, *, existing_tags=())` resolves the current app's dictionary and returns ordered `TagAssignment` values. Its pure counterpart, `match_aliases`, accepts alias rules explicitly, making literal matching and ambiguity rules separately testable.

`ingestion.classifier.classify_entry(entry, *, feed_id, publisher_id, default_category_id=None, existing_categories=(), existing_tags=())` composes these services into a `ClassificationResult`. It is exported through `ingestion.stages.classify` and the stage package. It accepts the shared `ValidatedEntry` and scalar feed context, without a source type or adapter dependency.

## Category behaviour

- Preserve the default feed category first. Resolve each label at feed → publisher → global precedence. An explicit ignored mapping stops lookup for that label, including taxonomy-slug fallback.
- When no explicit mapping exists, match the normalized label against normalized category slugs. Then apply title-only literal keyword phrases.
- Fill at most two automatic category slots. Mapped and keyword candidates use `(sort_order, slug, id)` ordering, independent of feed label or database return order. Duplicate IDs do not consume another slot, and feed provenance takes precedence over keyword provenance.
- Process every label for unmapped reporting, even after filling category slots. Return distinct normalized unknown labels in stable order. Empty labels and explicitly ignored labels are omitted.
- Fall back to Top Stories when no automatic category matches. Return `uncategorised` when Top Stories is the only final category, including a Top Stories default.
- Preserve supplied manual links and their provenance. Replacing an automatic selection of the same ID with its manual assignment does not change its position; unmatched manual categories append in ID order and may make the final result exceed two categories.
- Raise `NotFound` for a missing required fallback/default/mapping target and `Conflict` for conflicting scoped mappings after normalization. Never silently create taxonomy data to make classification succeed.

## Tag behaviour

- Match normalized literal words/phrases separately in title and summary; an alias cannot be assembled across the two fields. Padded-token containment implements boundaries without executing admin-supplied regex or code.
- Normalize with the shared NFKD/lowercase/accent/punctuation/whitespace rules. Existing URL and content hash generation is unchanged.
- Exclude empty aliases and aliases shorter than four non-space characters unless `is_acronym` is explicitly true. Matching remains case insensitive; uppercase input does not grant acronym eligibility.
- Deduplicate multiple aliases of a tag. An ambiguous alias requires another active tag matched by an eligible unambiguous alias. Two ambiguous matches, multiple aliases of one tag, and a manual assignment alone cannot supply that independent evidence.
- Query only active tags for the automatic dictionary. Supplied existing manual assignments remain preserved with `manual` provenance; the matcher does not newly infer inactive tags. Return results ordered by tag ID.
- Manual negative exclusions still have no persistence representation. These services preserve explicit manual links but do not claim that a removed link can stop future automatic matching without the later editorial exclusion design.

## Dictionary lifecycle

The cache is stored in `current_app.extensions['tag_dictionary']`, holding immutable scalar alias rules and an app-local lock. It is isolated between Flask apps and serializes concurrent reloads. It stores no ORM instances or Flask session state.

The loader uses a separate, short-lived database read connection. It therefore cannot retain an uncommitted alias edit from the caller's scoped session after rollback. It also does not autoflush caller changes. Category reads use `db.session.no_autoflush` for the same read-only guarantee.

The Redis reader contract is **`v:tag_dictionary`**, a nonnegative integer string. A changed version, or deletion of a previously present version key, forces a reload on the next call. Stage 3.6 must publish this version only after a committed tag/alias mutation; no version-writing hooks are implemented by these stages.

Independently of version availability, a cached dictionary refreshes after at most 60 seconds. Redis errors or invalid version values are logged by exception class only and use a five-second retry backoff, avoiding a connection timeout on every entry. The SQL fallback still refreshes at the age bound. A failed database reload propagates without advancing freshness or indefinitely returning an expired snapshot. Redis restart with a coincidentally unchanged version is covered by this bounded refresh; generation-aware invalidation remains Stage 3.6 work.

## Read-only boundary and later integration

Classification does not commit, insert article links/flags/reviews/observations, enqueue tasks, or mutate the validated entry. `ClassificationResult.flags` contains **additional** flags; the validated entry retains Stage 3 flags. Stage 3.5 persistence must combine them and apply the existing hold rules atomically. Existing assignments may be passed for duplicate/reclassification cases; applying or removing database associations remains the owning save/update service's responsibility.

The existing feed orchestrator is not activated with this function yet: full classified persistence and pipeline wiring remain Stages 3.5/3.8. No schema, API route, OpenAPI artifact, dependency, or environment variable changes are introduced by Stages 3.2–3.3.

## D18 seed boundary

The active seed dictionary remains 81 tags, with conservative false alias flags from Stage 3.1. The 69-tag expansion and 14-alias annotation proposals remain separate review files. The Tinubu/CBN/Abuja acceptance tests explicitly construct eligible test aliases; this demonstrates the matching contract without approving or activating proposed production metadata. A short unannotated `cbn` alias remains ineligible until the required D18 review and explicit metadata update.

## Verification

The targeted unit check passed **36 tests** before the full-suite integration run:

```text
test_category_resolution.py   18 passed
test_alias_tagging.py         10 passed
test_stage5_classify.py        1 passed
test_tag_dictionary.py         7 passed
```

Integration tests exercise the real two-query category loader with 200 unknown labels, inactive-tag filtering, preservation of existing manual links, unchanged table counts, no implicit flush, committed-only dictionary loading, and Redis-version refresh after committed deactivation. Unit tests cover category priority/order, ignored mappings, slug/keyword fallback, normalization, word boundaries, literal patterns, ambiguity, manual provenance, app isolation, concurrent calls, Redis failure/backoff, failed SQL refresh, and corrupt version values. The Stage 5 test parses both RSS and sitemap fixtures, normalizes equivalent entries, and obtains identical results without network/database access.

The complete isolated backend suite passed **261 tests**, including **66 integration tests**, with zero skips (292.90 s). The run also exercised Stage 3.1 migration round trips; its 24 existing `get_engine()` deprecation warnings are unchanged. Ruff lint/format pass (99 backend files), strict mypy passes on **54 application files**, and all **six import contracts** pass. Frontend lint, typecheck, formatting, both tests, and the production build pass; its configured high-severity audit threshold passes with the previously reported one moderate advisory. Hosted CI was not run in this stage.

Backend Bandit and the pinned-requirements dependency audit also pass; the latter reports no known vulnerabilities. The isolated runner removed its test services and network after the full run. No fresh Git-history secret scan is claimed.
