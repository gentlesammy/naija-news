#!/usr/bin/env bash
# Standalone disposable services only; never combine with development Compose.
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
project_name="naijanews-test-$(openssl rand -hex 6)"
TEST_POSTGRES_PASSWORD="$(openssl rand -hex 16)"
TEST_REDIS_PASSWORD="$(openssl rand -hex 16)"
export TEST_POSTGRES_PASSWORD TEST_REDIS_PASSWORD
compose=(docker compose -f "$repo_root/docker-compose.test.yml" -p "$project_name")

cleanup() {
    test_exit=$?
    trap - EXIT
    # This exact random project owns only this invocation's disposable tmpfs data.
    if ! "${compose[@]}" down --remove-orphans; then
        if [[ "$test_exit" -eq 0 ]]; then test_exit=1; fi
    fi
    exit "$test_exit"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if [[ "$#" -eq 0 ]]; then set -- --require-integration; fi
"${compose[@]}" up -d --wait postgres-test redis-test
"${compose[@]}" run --rm --no-deps backend-test "$@"
