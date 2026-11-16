#!/usr/bin/env bash
set -euo pipefail
task_script_directory="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
exec python3 "$task_script_directory/accept-public-frontend.py" "$@"
