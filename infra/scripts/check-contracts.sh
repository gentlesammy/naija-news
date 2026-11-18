#!/usr/bin/env bash
# Compare with the reviewed working artifacts, including intentional uncommitted updates.
set -euo pipefail
repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"
artifacts=(docs/openapi/v1.json docs/openapi/v1-admin.json frontend/src/lib/api/schema.d.ts frontend/src/lib/api/response-contract.json frontend/src/lib/api/admin-schema.d.ts frontend/src/lib/api/admin-response-contract.json)
before="$(sha256sum "${artifacts[@]}")"
docker compose run --rm --no-deps openapi-export
pnpm --dir frontend types
pnpm --dir frontend types:admin
after="$(sha256sum "${artifacts[@]}")"
if [[ "$before" != "$after" ]]; then
    echo 'Contract regeneration changed artifacts; review them and rerun this check.' >&2
    exit 1
fi
echo 'OpenAPI and generated types regenerate identically.'
