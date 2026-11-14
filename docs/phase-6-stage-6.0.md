# Stage 6.0 baseline and contract

Date: 2026-11-14. Base commit: `95dd9b0`, branch `feat/phase-4-prerequisites`.
The working tree was clean before implementation. The owner's request to implement
Milestone 6 explicitly authorizes this work while earlier acceptance gates remain
open; it does not signify earlier phase acceptance or a performance waiver.

Reviewed README, AGENTS, architecture, milestone6_plan and ADR 0011. The owner has
replaced publisher imagery with category letter icons. Existing workflow definitions
and disposable local runners are available; no Git remote or hosted CI run exists.
Phase 4/5 performance failures and phase sign-offs remain as previously recorded.

## Inventory and decisions

- The former head was c510001. Image metadata existed in `images` and
  `articles.image_id`; the save service registered pending URLs and retention deleted
  orphan metadata. There was no application storage/media service or image task,
  nor a Pillow/boto3 dependency. No AWS account or external bucket was accessed.
- RSS/Atom and sitemap adapters collected candidate URLs; validation forwarded one
  to persistence. Remove extraction/transport/registration, retaining all seven
  ingestion stages, feed fetching, sanitization and deduplication.
- Both persisted automatic leads and public live lead selection preferred images.
  Remove that preference consistently; summary presence, publication time and ID
  remain. Valid manual locked leads remain authoritative.
- Public articles already serialize image as null, including search and nested
  stories. Retain that v1 property and update its description. Category fields and
  API types already suffice for icons; no new API field or network request is needed.
- Actual public story schemas expose a lead article, not the internal primary
  category. Use the lead's first ordered category; do not fetch internal metadata.
- Category letters use the first two uppercase letter graphemes, preserving accents;
  insufficient/missing letters yield NN. Shared JSON fixtures include case expansion,
  combining marks and supplementary-plane letters. Any API category slug maps
  deterministically into the fixed palette; a missing slug is neutral.
- Retirement uses new migration c650001 after c510001. Runtime no longer needs the
  old schema and can run before its drop. Stop old processes before upgrading.
  Downgrade recreates schema with empty image metadata; recovering old values needs
  a pre-upgrade backup. No live database migration was performed for implementation.
- `images_pruned` remains a deprecated zero-valued report field for CLI/task callers.
  Existing retention preview and transaction behavior remain covered.

The previous 1,111-test run is historical. Fresh implementation checks and remaining
limits are recorded in [verification](phase-6-verification.md). The
[handoff](phase-6-handoff.md) describes release ordering and the bounded maintenance
command; production deployment and Phase 7 news pages remain separate work.
