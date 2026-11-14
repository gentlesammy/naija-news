# Phase 6 category icon handoff

Date: 2026-11-14. Implementation based on `95dd9b0`; see
[verification](phase-6-verification.md), [baseline](phase-6-stage-6.0.md),
[plan](../milestone6_plan.md) and [ADR 0011](adr/0011-category-icons-replace-publisher-images.md).
Local implementation and formal phase acceptance have separate statuses. Hosted CI
and owner sign-off remain pending; earlier Phase 4/5 performance failures remain open.

## Web and mobile consumption

Publisher image extraction, registration, model storage and processing are retired.
The v1 `image` property remains present and null, for compatibility. No image URL,
proxy endpoint, new client fetch or stored icon asset is required.

`frontend/src/lib/category-icon.ts` supplies `categoryLetters`, `articleCategory`,
`storyCategory` and `categoryColor`. Their API inputs come from generated OpenAPI
types. The reusable `CategoryIcon` component renders text/CSS on the server. Actual
headline/page integration remains Phase 7; the current UI remains the health shell.

| Input | Result |
|---|---|
| Politics | PO |
| Business | BU |
| Sports | SP |
| Science & Tech | SC |
| Ọ̀yọ́ | Ọ̀Y |
| ßport | SS |
| Missing name, one letter, or punctuation only | NN |

Normalize the name to NFC, uppercase without locale-dependent casing, segment
graphemes, select those beginning with Unicode letters, and take two. Keep combining
marks attached to their letter. If fewer than two are available, use NN. Mobile
implementations must match [the shared fixtures](../frontend/src/lib/category-icon-fixtures.json).
Do not derive word initials or use two UTF-16 code units.

Articles use the first element of the API's ordered categories list, regardless of
the current page filter. Category views use their category. Public stories have no
primary-category field, so use their public lead's first category, then NN. No extra
request is necessary. Letters can collide; the full category label identifies it.

The palette uses a scalar-value slug hash: start at zero, then unsigned 32-bit
`hash = hash * 31 + codepoint`; select `hash % 4` from
`#1e40af`, `#166534`, `#6b21a8`, `#9a3412`. Missing slugs use `#374151`.
Letters are white; tests check AA contrast for all colors. Renaming preserves slug
color, while letters reflect the current name. New API slugs get a stable palette color.

```tsx
<CategoryIcon category={articleCategory(article)} />
// Beside a visible category label, avoid duplicate screen-reader output:
<CategoryIcon category={category} size="compact" decorative />
```

Standard icons reserve 3rem square; compact icons reserve 2rem square and cannot
shrink. Font sizes use rem for zoom. Informative icons expose the full category name
as their accessible label; missing categories announce News. Decorative copies are
hidden from assistive technology. Values are escaped React text, without images,
SVG, canvas, HTML injection or remote fonts/assets. See the
[static component preview](evidence/phase6/category-icons.html).

## Backend and release operations

New saves and duplicate merges no longer register image rows. The adapters/validated
entry values contain no image candidate fields. Feed image markup may exist in the
incoming XML/HTML fixture, but sanitized article summaries remain plain text and no
image download is made. The seven-stage pipeline and arrival semantics are preserved.

Both automatic and public live story leads use a nonblank summary first, then
earliest publication time and lowest article ID. Valid locked manual leads remain.
Public GETs do not repair stored rows. Run the bounded owning service through CLI to
reconcile historical leads when rolling out this policy:

```powershell
docker compose run --rm --no-deps api flask --app wsgi stories reconcile-leads --limit 100
# If next_after_id is present, repeat with that value:
docker compose run --rm --no-deps api flask --app wsgi stories reconcile-leads --after-id 123 --limit 100
```

Each invocation takes the shared assignment lock, processes at most 100 stories and
commits one batch. A retry is idempotent; continue by ID until next_after_id is None.
Affected scopes publish only after commit; failure rolls back changes and intent.
No new public arrivals are allocated. Caller-owned transactions are rejected without
rollback. The report's changed count includes repaired public aggregate metadata.

Migration order: **c650001 after c510001 after c410001 after c430001**.

1. Take and validate a PostgreSQL backup outside the container/checkout; use the
   existing [backup and isolated restore guidance](phase-5-handoff.md#backup-upgrade-and-rollback).
   Record the application version, migration revision and backup checksum.
2. Stop API/worker/beat and any other old readers/writers; deploy the image-independent
   release. Keep development data volumes. Do not mix old ORM processes with the drop.
3. Apply `docker compose run --rm --no-deps migrate`, then confirm c650001 using
   `docker compose run --rm --no-deps api flask --app wsgi db current`.
   PostgreSQL ALTER/DROP needs ownership/appropriate migration privileges and locks;
   rehearse maintenance time on a populated isolated restore.
4. Reconcile historical leads in bounded pages, then resume the compatible services.
   The worker no longer subscribes to media/images queues. Do not flush Redis or
   discard unknown broker messages; investigate any legacy producers first.
5. For rollback, keep all old processes stopped. With migration code containing
   c650001, run `flask --app wsgi db downgrade c510001` through the API service.
   The old nullable FK/index/table are recreated but image rows and old associations
   are not recovered. Restore from backup if those values are required before starting
   a compatible older release. Category/editorial/article/search data survives the drop.

No live upgrade or development-data deletion was performed by this implementation.
Image retirement was exercised only on disposable PostgreSQL. Retention no longer
queries image tables; its dry run remains SELECT-only. `images_pruned` remains zero
in CLI/task reports as a deprecated compatibility field.

No MinIO, image SDK, storage service, media task or media infrastructure was added.
No external bucket inventory/deletion was performed; any operator-provisioned media
resources need a separate reviewed cleanup inventory. S3 backup plans remain separate.
Refresh delivery stays disabled until Phase 7's receiver and external path denial;
D18 drafts remain inactive.

## Acceptance and owner actions

Local test/static/contract results and failed trials are tracked in verification.
The full run passed 1,120 tests; the final five-case retirement module and current
required collection also passed. All 25 current Phase 4/5/6 requirement groups have
executed coverage across those runs. Frontend tests/build pass. Its audit retains
one existing moderate minimatch advisory and returned exit 1; no clean aggregate
audit/CI pass is claimed. Backend requirements have no known vulnerabilities.
Browser visual review is pending: the Browser plugin could not start because the
Windows sandbox helper failed with access denied. Server rendering, component
semantics and computed palette contrast have automated coverage; the static preview
is available for visual review and zoom checks.

GitHub setup remains pending: configure the repository/remote, push the feature
branch, open a PR, enable Actions, obtain its first green run and configure required
checks/branch protection. Local workflow definitions are not hosted execution.
No run/PR URLs are claimed. Review retained Phase 3–5 gates and record owner/date,
evidence commits, visual disposition and hosted/performance dispositions before
formal sign-off. Current owner sign-off: **pending**.
