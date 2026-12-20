#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export COMPOSE_PROJECT_NAME="olist-delta-$(openssl rand -hex 8)"
dc=(docker compose -f compose.yaml --profile lakehouse)
"${dc[@]}" config --quiet
cleanup() {
    code=$?
    trap - EXIT
    "${dc[@]}" down --timeout 30 || code=1
    exit "$code"
}
trap cleanup EXIT
"${dc[@]}" run --rm --no-deps -T lakehouse
