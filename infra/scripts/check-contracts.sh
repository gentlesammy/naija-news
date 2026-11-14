#!/usr/bin/env bash
# Compare with the reviewed working artifacts, including intentional uncommitted updates.
set -euo pipefail
repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"
before="$(sha256sum docs/openapi/v1.json frontend/src/lib/api/schema.d.ts frontend/src/lib/api/response-contract.json)"
docker compose run --rm --no-deps openapi-export
pnpm --dir frontend types
after="$(sha256sum docs/openapi/v1.json frontend/src/lib/api/schema.d.ts frontend/src/lib/api/response-contract.json)"
if [[ "$before" != "$after" ]]; then
    echo 'Contract regeneration changed artifacts; review them and rerun this check.' >&2
    exit 1
fi
echo 'OpenAPI and generated types regenerate identically.'
