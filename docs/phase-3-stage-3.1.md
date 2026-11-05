# Phase 3 Stage 3.1 — Shared inputs, schema, and seed preparation

Date: 2026-11-05. Branch: `feat/phase-3-shared-data`, based on the committed Stage 3.0 baseline.

Stage 3.1 implementation is verified. D18 seed activation remains subject to owner review; Stage 3.2 category resolution has not started.

## Implemented

- `app/core/entries.py` defines `ValidatedEntry`, hold flags, ordered category/tag assignments with typed provenance, and an immutable `ClassificationResult`. Services consume these values without importing the ingestion validation module. Existing validation imports remain compatible.
- `core/text.normalise_text` supplies the existing title normalizer's NFKD/lowercase/accent/punctuation/whitespace behavior. `normalise_title` delegates to it. Underscores remain word characters to preserve existing title/content hashes; URL canonicalization is unchanged.
- `TagAlias` has explicit `is_acronym` and `is_ambiguous` booleans, defaulting to false. No acronym eligibility is guessed from lowercase stored text.
- `CategoryMapping` rejects invalid scope/target combinations. PostgreSQL `NULLS NOT DISTINCT` enforces global-label uniqueness with a null scope ID. Its category FK restricts deletion: reassign/remove a mapping before deleting its category, rather than leaving a nonignored mapping with no target.
- `ReviewItem` supports open-item uniqueness, resolved/dismissed history, bounded plain-text fields, JSON details, and nullable future admin actor IDs. It adds persistence only; review services/admin routes follow later.
- `UnmappedLabelObservation` stores one feed/label/article URL hash/UTC day bucket, with a bounded optional headline sample and a day index for future retention. Feed deletion cascades observations. Ingestion writing and the 30-day maintenance integration follow in later stages.
- Every new model is registered and included in integration-test cleanup.

## Migration c31a001

The new revision follows `b2d90989359f`; the merged initial migration is untouched. It normalizes existing alias/mapping label spellings, preserves row IDs/tag ownership, backfills both alias flags to false, adds the two tables, and applies mapping constraints.

Before mutation, it checks for normalized alias collisions (including two aliases of the same tag), normalized mapping collisions, empty aliases/labels, and invalid mapping scope/target combinations. It refuses ambiguous data with an actionable error instead of deleting records or silently selecting a winner. Resolve flagged rows explicitly before retrying. SQL values are bound parameters; the normalization routine is frozen inside the migration so future application changes cannot alter migration behavior.

The downgrade removes the new schema and restores the previous mapping FK/uniqueness policy. **Normalized spellings remain normalized on downgrade**; original accents/punctuation are not restored. New review/observation data and alias annotation columns are removed by downgrade. This is tested on disposable services and must be considered before running a real rollback.

Apply `flask --app wsgi db upgrade` in the intended backend environment before running the new models against that database. Development data was not migrated by the implementation tests; the new revision was exercised only on disposable test services.

## Seeds and D18 review

The active `seeds/tags.yaml` remains an 81-tag dictionary: 37 places (36 states plus FCT), 16 people, 20 organisations, and 8 topics. Existing public identities, including the `pete-obi` slug, are preserved. This stage does not validate whether existing office-title aliases remain current.

Prepared review artifacts:

| File | Proposal | Activation |
|---|---|---|
| [phase3_tags.proposed.yaml](../backend/seeds/review/phase3_tags.proposed.yaml) | 69 additional recurring-topic tags, giving 150 total; covers public services, economy, environment, rights, technology, and culture | Not loaded by normal `flask seed` |
| [phase3_alias_metadata.proposed.yaml](../backend/seeds/review/phase3_alias_metadata.proposed.yaml) | Explicit annotations for 14 existing aliases, including CBN/FCT and ambiguous phrases | Not loaded or applied automatically |

Architecture decision D18 and ADR 0002 require owner review before activating dictionary expansion or alias annotations. Review the labels, false-positive risk, and acronym exceptions. Short place/person strings such as `aba`, `eko`, `jos`, and `obi` remain ineligible under the future matcher unless the approved policy supplies suitable longer aliases; they are not silently reclassified as acronyms.

The seed loader accepts legacy alias strings and reviewed metadata mappings:

```yaml
aliases:
  - central bank of nigeria
  - alias: CBN
    is_acronym: true
    is_ambiguous: false
```

It normalizes before comparing identities, deduplicates equivalent aliases within the same tag, and rejects cross-tag collisions or conflicting input metadata before adding rows. Unknown metadata keys, quoted booleans, invalid/empty/overlong aliases, and non-list alias collections are rejected. Existing tag names, activation states, alias ownership, and metadata are never overwritten by repeat seeding. Consequently, approval of existing-alias annotations must be followed by an explicit reviewed update; rerunning an insert-only seed cannot apply them to existing rows.

## Verification

- Before the seed fix, `test_seed_rejects_conflicting_normalized_aliases_before_inserting` failed with `DID NOT RAISE ValueError` for competing `Ọ̀yọ́`/`oyo` aliases. It passes with the fix.
- First complete suite: **220 passed**. Final suite after draft-isolation/metadata cases: **222 passed**, including **63 real-service integration tests**, with zero skips (88.46 s). Both used the isolated runner and cleaned up their test projects.
- Migration tests cover base → initial → head, head → initial → head, populated alias normalization, collision refusal without partial changes, and metadata/schema comparison with no drift.
- Schema tests cover global null-scope uniqueness, invalid mappings, restricted category deletion, open-review uniqueness/history, review constraints, observation replay/day boundaries, and feed cascades.
- Seed tests cover idempotence, manual-edit preservation, legacy strings plus explicit metadata, normalization collisions, draft separation, and the full 150-tag proposal in the disposable database.
- Ruff lint/format pass (90 backend files), strict mypy passes (50 application files), and all six import contracts pass.
- Backend Bandit and the pinned-requirements dependency audit pass; the latter reports no known vulnerabilities.
- Frontend lint, types, formatting, both tests, and production build pass. Its high-severity audit threshold passes with one moderate advisory, as in Stage 3.0.
- No API schemas/routes changed; OpenAPI and generated frontend types are unchanged. No new dependencies were introduced.

Migration round-trip tests surface 24 existing deprecation warnings from `migrations/env.py` calling Flask-SQLAlchemy's `get_engine()`. The tests pass; the older migration environment is not changed in this stage. Hosted CI remains unavailable in this checkout without a configured remote. The Stage 3.0 report retains its historical measurements separately.
