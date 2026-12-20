#!/usr/bin/env bash
# Requires a fresh job-specific Compose project, never a user's MongoDB.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ ${GITHUB_ACTIONS:-} == true && ${COMPOSE_PROJECT_NAME:-} =~ ^olist-sync-[0-9]+-[0-9]+$ ]]
export DB_NAME=olist_ci DB_USER=olist_ci MONGO_DB=olist_ci MONGO_USER=olist_ci
DB_PASSWORD=$(openssl rand -hex 24)
MONGO_PASSWORD=$(openssl rand -hex 24)
export DB_PASSWORD MONGO_PASSWORD
dc=(docker compose -f docker-compose.yml -f compose.sync.yaml --profile kafka)
worker="$COMPOSE_PROJECT_NAME-worker"
cleanup() {
    code=$?
    trap - EXIT
    if [[ $code != 0 ]]; then docker logs --tail 25 "$worker" || true; fi
    docker rm -f "$worker" >/dev/null 2>&1 || true
    "${dc[@]}" down --volumes --timeout 60 || code=1
    exit "$code"
}
"${dc[@]}" config --quiet
trap cleanup EXIT
"${dc[@]}" build app
"${dc[@]}" up -d --wait --wait-timeout 240 db mongo kafka
"${dc[@]}" exec -T kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9092 \
    --create --topic olist.orders.refresh.v1 --partitions 3 --replication-factor 1
"${dc[@]}" run --rm --no-deps -T app python -m pytest -q tests/ci_smoke.py
"${dc[@]}" run -d --name "$worker" --no-deps -T app python tests/ci_order_sync.py interrupt
for i in {1..90}; do
    if docker logs "$worker" 2>&1 | grep -q READY_TO_KILL_MONGO; then break; fi
    sleep 1
done
docker logs "$worker" 2>&1 | grep -q READY_TO_KILL_MONGO
"${dc[@]}" kill -s SIGKILL mongo
docker exec "$worker" touch /tmp/mongo-offline
[[ $(timeout 90 docker wait "$worker") == 0 ]]
docker logs "$worker" 2>&1 | grep MONGO_OFFLINE
"${dc[@]}" up -d --wait --wait-timeout 180 mongo
"${dc[@]}" run --rm --no-deps -T app python tests/ci_order_sync.py verify
