# ADR 0011: Category letter icons replace publisher images

Date: 2026-11-14. Status: implemented locally; acceptance tracked in
[Phase 6 verification](../phase-6-verification.md).

## Context and decision

While requesting the Phase 6 implementation plan, the owner instructed: “Lets phase
out use of image. Instead we should use two letters of the category name as an icon
image”. This replaces the publisher-image proxy scope in architecture §§7a and 15.
It does not grant acceptance of earlier phases or authorize production deployment.

Render category letters as text in a fixed-size styled icon. Do not download,
process, upload or serve publisher images, generate bitmap files, or add an image
proxy endpoint. S3/CloudFront media, MinIO, Pillow, boto3 and media workers are no
longer Phase 6 deliverables. S3 backup requirements in the later deployment phase
remain separate.

## Implementation contract

- Use the first two letters of the category name, not word initials: Politics →
  `PO`, Business → `BU`, Sports → `SP`. Preserve accents. Normalize to NFC, uppercase
  with locale-independent Unicode casing, select letter grapheme clusters while
  ignoring whitespace/punctuation/digits, and take two. Use `NN` when fewer than two
  letters are available or the category is absent. Shared fixtures must cover
  combining marks and case expansion; do not split UTF-16 code units.
- An article uses the first category in its existing public ordered `categories`
  list (currently sort_order, slug, ID). A category view uses that category. A story
  uses a public primary category if the contract supplies one; current v1 stories
  expose only their public lead, so use that article's first category, then `NN`.
  Filtering must not silently change an article's icon. No extra request per card
  is allowed. Stage 6.0 confirmed no public primary-category field exists.
- Existing category names, slugs and IDs remain the API source. Derive the letters
  in the web client; document the same rules and fixtures for future mobile clients.
  Do not add handwritten API types, an icon URL, or stored generated icon data.
- Keep the existing v1 `image` property present and null for compatibility. Remove
  descriptions that promise processed media in Phase 6. Removing the property would
  be a separate versioned contract decision.
- Use a small fixed accessible palette, stable by API category slug; missing slugs
  use a neutral fallback. Letters need not be unique: the full category label remains authoritative.
  Render with text/CSS, never HTML injection, fetched SVG or a data URL. When adjacent
  text already names the category, hide the decorative icon from assistive technology;
  otherwise expose the full category name as its accessible label.

The first-category selection, fallback and Unicode rules were confirmed for local
implementation in [Stage 6.0](../phase-6-stage-6.0.md). Shared fixtures and the handoff
define the exact current behavior.

## Retirement and compatibility

Stop new image registration and candidate collection; remove image presence from
automatic story lead preferences without changing locked manual leads. Preserve
the seven ingestion stages, deduplication, public visibility and arrival semantics.
The current image table and Article.image_id are legacy metadata, not evidence of a
deployed storage pipeline. Retire them only after all readers/writers are updated,
using a new reversible schema migration after the verified current head. Do not
rewrite existing migrations. Downgrade can recreate schema but cannot recover deleted
source metadata; document backup/restore requirements honestly.

No object storage exists in the inspected application implementation. Verify the
actual environment before cleanup; discovery of external objects requires a separately
reviewed cleanup procedure, never a speculative bucket deletion.

## Consequences and verification

Phase 6 becomes a smaller backend retirement and frontend component phase. News
pages, search UI and the revalidation receiver remain Phase 7. The current health
shell can remain a health shell; test the reusable component in an isolated harness.
The old image-safety and media-delivery acceptance cases are superseded by icon,
no-fetch, compatibility and retirement cases in [the plan](../../milestone6_plan.md).
Feed SSRF protection and all other security defaults remain in force.

Local correctness, historical failed Phase 4/5 performance, hosted CI and owner
sign-off retain separate statuses. GitHub setup and hosted execution are pending.
