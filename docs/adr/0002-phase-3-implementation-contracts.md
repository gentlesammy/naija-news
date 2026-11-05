# ADR 0002: Phase 3 classification, visibility, and refresh contracts

- Status: Accepted for the Phase 3 implementation plan; runtime implementation follows in Stages 3.1–3.8.
- Date: 2026-11-05
- Scope: Stage 3.0 of [milestone3_plan.md](../../milestone3_plan.md).

## Context

Architecture §§7d, 8a, and 10a define the Phase 3 behaviour. Some details need a deterministic contract before schema and service work starts. This ADR settles those details without implementing later stages or weakening the publisher SSRF policy. It supplements ADR 0001; Flask, layer boundaries, and service-owned transactions remain in force.

## Category selection and duplicate updates

For a newly classified entry, choose at most two distinct automatic categories, in this order:

1. The feed's default category.
2. Mapped feed labels, ordered by destination category `(sort_order, slug, id)`.
3. Title keyword matches, ordered by the same tuple.

Resolve each label at feed, publisher, then global scope. An explicit ignored mapping stops lookup for that label. If no explicit mapping exists, a normalized label matching a normalized category slug may supply a feed category; otherwise record it as unmapped. An ignored label is not unmapped. Keywords are literal whole words/phrases. Duplicate IDs keep the highest-precedence provenance (`feed` before `keyword`). With no result, select Top Stories and add `uncategorised`; a feed explicitly defaulting only to Top Stories also gets that flag.

The two-category cap applies to one automatic classification result. A URL duplicate found in another feed may add that feed's selected categories; accumulated categories can therefore exceed two. This preserves the existing cross-feed merge behaviour. Never delete previously linked categories merely to enforce the per-entry cap. Manual links retain `manual` provenance even when automation selects the same ID. Reclassification/removal of automatic links is a separate operation, not a side effect of deduplication. Existing level-1 GUID and level-3 content-hash skip rules remain unchanged.

## Alias eligibility and ambiguity

Normalize aliases and matching text consistently with lowercase, Unicode accent removal, punctuation-to-space, and collapsed whitespace. Use literal token/phrase boundaries. Do not change stored URL/content hashes as part of extracting shared normalization.

Stage 3.1 adds explicit `is_acronym` and `is_ambiguous` metadata to aliases. A short alias (fewer than four normalized non-space characters) is eligible only if explicitly marked as an acronym, such as CBN, FCT, or APC. Acronym matching is case insensitive; eligibility is not inferred from an already-lowercased stored value. Existing short aliases start ineligible unless the reviewed seed/backfill marks them explicitly. No destructive alias cleanup is implicit in this decision.

An ambiguous alias requires a different, active tag matched by an eligible **unambiguous** alias in the same title/summary. Two ambiguous matches cannot validate one another. Multiple aliases for one tag count as one tag, not independent supporting evidence. Inactive tags never match.

Existing manual links are preserved. The current link table cannot represent a manual negative override; do not claim otherwise. Persistent manual exclusions belong to the later editorial design. The dictionary expansion and acronym/ambiguity annotations remain subject to the owner's D18 seed review before activation.

## Minimal review and unmapped-label persistence

Stage 3.1 introduces the `ReviewItem` persistence needed by ingestion, using architecture §7b's fields and partial uniqueness on open `(type, entity_type, entity_id)` items. Actor/assignment references remain nullable until admin accounts exist. Services may upsert details into an existing open item within the caller's transaction; they do not commit independently. No admin route, permissions system, notification workflow, or auto-dismiss job is introduced in Phase 3.

Use one open clustering-suggestion item per newly created story, with bounded details containing its best candidate cluster and score. Store distinct decisions with ordered cluster IDs and suppress suggestions for decided pairs. Existing `ArticleFlag` stores article-level flags; the associated open review item summarizes the current flags. Large-cluster reviews use the same idempotent open-item rule.

For unmapped labels, Stage 3.1 adds daily observation buckets keyed uniquely by `(feed_id, normalized_label, article_url_hash, observed_day)`. Each bucket represents one observed article/label/day; replaying an identical feed within the day does not increment it. Counts shown later are explicitly article-day observations, not fetch counts or lifetime unique articles. Keep only normalized/truncated label text and a bounded headline sample, not raw feed bodies. Persist only observations from entries reaching save or duplicate-metadata handling. Ignore rejected entries. Retain observations for 30 days through bounded maintenance, and include the new table in test cleanup. Future dashboard results aggregate these buckets by label and feed.

## Visibility and story aggregates

Automatic clustering candidates and the incoming article must be publicly eligible: article `visibility == visible`, no `duplicate_of_id`, and active publisher and feed. Held/hidden entries are still saved, with flags and review items, but start as isolated singleton memberships. They cannot join or influence public stories through automatic assignment.

Public aggregate fields count only eligible members: `article_count`, distinct `publisher_count`, primary category, lead, and score. For a cluster with no eligible members, counts and score are zero and lead/primary category are null; public read services in Phase 4 omit it. Keep physical membership separate from public counts. Cluster timestamps for public ranking derive from eligible members; when there are none, retain internal membership timestamps but never rank or expose that story.

Choose primary category by eligible-member frequency, then `(sort_order, slug, id)`. Choose the lead by the article's metadata quality `(has image record, has nonempty summary)`, descending, then earliest `(published_at, id)`. Pending image registration is a metadata signal only; an API must still return no image until processing succeeds.

Automatic assignment excludes locked clusters. Maintenance may repair counts and a deleted/ineligible lead, while preserving membership and a still-valid manually chosen lead. It must not undo an editorial merge/split. Retention must repair affected clusters even if the lead survives. Age is measured with an injected UTC reference time, clamped at zero; score is `publisher_count ** 0.8 * 2 ** (-age_hours / 6)`. Phase 4 must evaluate current decay when reading/ranking rather than assume a stored score ages by itself.

## Cache lifetime and transaction semantics

The application's cache contract uses a **60-second hard freshness lifetime** for API response data and tagged Next.js fetches. Replace the contradictory five-minute response-cache statement in §10a. A five-minute `stale-while-revalidate` HTTP allowance does not provide a 60-second fallback; Phase 4's responses therefore use `Cache-Control: public, max-age=60, must-revalidate` without that stale allowance. A client disconnected from the server is not covered by an API freshness guarantee. Active-page polling remains the separate 60-second banner mechanism.

This is a future consumer contract, not an implemented Phase 3 read cache. Phase 3 supplies scope versions and refresh delivery. Redis/HTTP failure is logged and does not turn an already committed save into a failed save. Consumers in Phases 4/7 must bypass invalid version reads and enforce the hard lifetime rather than serve indefinitely stale data. Preserve data generation time and remaining freshness through each layer so recaching a nearly expired response cannot restart its 60-second freshness clock. Redis resets must also invalidate downstream generation identity, not revive an older version key.

`invalidate_after_commit(scopes)` registers transaction-local intent before commit and acts only after a successful **outer** commit. Savepoint release does not dispatch; savepoint rollback discards that savepoint's intent; outer rollback discards all intent. Models are resolved to scalar scopes before commit. Core imports no business layers. Task publication is injected during application initialization. No outbox/durable-delivery guarantee is added; TTL remains the failure backstop.

## Internal revalidation transport

Keep all actual outbound HTTP client calls in `core/security.py`. Publisher feed/image fetching continues through the existing `safe_fetch` public-address policy without exceptions.

The future internal sender in `core/revalidate.py` signs the body and calls a **separate, purpose-specific helper in `core/security.py`**. That helper obtains its sole destination from validated deployment configuration; callers cannot supply a URL. Its allowed origin is exactly the configured frontend origin and its only path is `/internal/revalidate`. Permit only HTTP(S), prohibit URL userinfo/query/fragment and redirects, and bound timeouts/request/response size. This helper permits private Docker networking only for that configured destination. It must never be called for feed, image, admin-preview, or user-supplied URLs. Keep tests for the publisher guard unchanged and add internal-target rejection tests when implementing Stage 3.7.

HMAC covers a UTC timestamp and the exact serialized request bytes, with sorted unique tags. The Phase 7 receiver verifies in constant time and allows at most 60 seconds of past/future skew. The deployment secret is configuration, not feed/admin data. Delivery is disabled until the receiver exists; cache invalidation still operates.

Debounce per frontend tag across workers for 10 seconds, accumulate late commits, and send after the window. Atomically preserve changes arriving during dispatch; retries must not lose tags or suppress them forever. Use the worker's existing `celery` queue for this task. Do not add an unconsumed queue named `default` merely because the architecture diagram uses that descriptive label.

## Consequences and boundaries

- Stage 3.1 needs new reviewed migrations for alias metadata, minimal reviews, observations, and mapping constraints; the initial merged migration is unchanged.
- Implemented mapping constraints use `NULLS NOT DISTINCT` for global-label uniqueness, valid scope/target checks, and a category FK with `RESTRICT` deletion so a category deletion cannot create an invalid nonignored mapping. Remove or reassign its mappings explicitly first. Migration `c31a001` refuses normalization collisions without deleting editorial rows; normalized spellings remain normalized on downgrade.
- Stage 3.0 adds isolated test tooling and records evidence. Classification, clustering, hooks, sender, and transaction refactors remain future work.
- Public endpoints, Next.js receiver, image processing/storage, historical backfills, and admin workflows stay in their assigned later phases.
- Architecture and agent instructions must describe the same transport and cache contracts. No publisher SSRF, authentication, session, audit, or admin security default is weakened.
