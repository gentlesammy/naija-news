#!/usr/bin/env bash
# Standalone disposable performance lab; never combine Compose files.
set -euo pipefail
repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
project_name="naijanews-bench-$(openssl rand -hex 6)"
output_name="benchmark-$(date -u +%Y%m%dT%H%M%S)-$(openssl rand -hex 3)"
output_path="$repo_root/backend/test-results/$output_name"
pause_development=false
args=()
for arg in "$@"; do
    if [[ "$arg" == --pause-development ]]; then pause_development=true
    else args+=("$arg"); fi
done
paused_ids=()
mkdir -p "$output_path"
BENCHMARK_POSTGRES_PASSWORD="$(openssl rand -hex 16)"
BENCHMARK_REDIS_PASSWORD="$(openssl rand -hex 16)"
export BENCHMARK_POSTGRES_PASSWORD BENCHMARK_REDIS_PASSWORD
compose=(docker compose -f "$repo_root/docker-compose.benchmark.yml" -p "$project_name")
cleanup() {
    benchmark_exit=$?
    trap - EXIT
    if ! "${compose[@]}" down --remove-orphans; then
        if [[ "$benchmark_exit" -eq 0 ]]; then benchmark_exit=1; fi
    fi
    restored=true
    for container_id in "${paused_ids[@]}"; do
        if ! docker unpause "$container_id" >/dev/null; then
            restored=false; benchmark_exit=1
        fi
    done
    printf '{"development_containers_paused":%s,"restored_after_run":%s}\n' "${#paused_ids[@]}" "$restored" > "$output_path/host-conditions.json"
    echo "Benchmark artifacts: $output_path"
    exit "$benchmark_exit"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
if "$pause_development"; then
    development_ids="$(docker compose -f "$repo_root/docker-compose.yml" ps -a -q)"
    while IFS= read -r container_id; do
        [[ -z "$container_id" ]] && continue
        # Compose also lists one-off quality/export jobs; leave those alone.
        one_off="$(docker inspect --format '{{ index .Config.Labels "com.docker.compose.oneoff" }}' "$container_id")"
        [[ "$one_off" == True ]] && continue
        container_state="$(docker inspect --format '{{.State.Status}}' "$container_id")"
        [[ "$container_state" != running && "$container_state" != restarting ]] && continue
        pause_deadline=$((SECONDS + 90))
        until docker pause "$container_id" >/dev/null 2>&1; do
            if (( SECONDS >= pause_deadline )); then
                echo 'Could not pause development service within 90 seconds' >&2
                exit 1
            fi
            sleep 0.25
        done
        paused_ids+=("$container_id")
    done <<< "$development_ids"
fi
docker info --format '{{.NCPU}}|{{.MemTotal}}|{{.OSType}}|{{.Architecture}}|{{.KernelVersion}}|{{.ServerVersion}}|{{.ContainersRunning}}' > "$output_path/host.txt"
"${compose[@]}" up -d --wait postgres-benchmark redis-benchmark
"${compose[@]}" run --rm --no-deps benchmark --output "test-results/$output_name" "${args[@]}"
