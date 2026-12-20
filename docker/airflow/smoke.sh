#!/usr/bin/env bash
# One isolated Airflow deployment. Optional --batch requires a disposable CI fixture.
set -euo pipefail
if [[ ${1:-} == --batch ]]; then
    [[ ${GITHUB_ACTIONS:-} == true && ${COMPOSE_PROJECT_NAME:-} =~ ^olist-ci-[0-9]+-[0-9]+$ ]]
    export BATCH_PROJECT="$COMPOSE_PROJECT_NAME"
fi
cd "$(dirname "$0")"
export COMPOSE_PROJECT_NAME="olist-af-$(openssl rand -hex 8)"
export AF_PORT=0
AF_DB_PASSWORD=$(openssl rand -hex 24)
AF_JWT_SECRET=$(openssl rand -hex 32)
AF_ADMIN_PASSWORD=$(openssl rand -hex 24)
AF_FERNET_KEY=$(openssl rand -base64 32 | tr '+/' '-_')
export AF_DB_PASSWORD AF_JWT_SECRET AF_ADMIN_PASSWORD AF_FERNET_KEY
dc=(docker compose -f compose.yaml --profile airflow)
echo "Airflow project $COMPOSE_PROJECT_NAME"
cleanup() {
    code=$?
    trap - EXIT
    if [[ $code != 0 ]]; then
        "${dc[@]}" ps -a || true
        "${dc[@]}" logs --tail 30 init scheduler processor api 2>&1 |
          grep -Ei 'error|traceback|exception|failed|invalid' |
          grep -Eiv 'secret|password|token|://|credential' || true
    fi
    "${dc[@]}" down --volumes --timeout 60 || code=1
    docker image rm "$COMPOSE_PROJECT_NAME-runtime:3.4.1" >/dev/null 2>&1 || true
    echo "AIRFLOW finished code=$code"
    exit "$code"
}
"${dc[@]}" config --quiet
trap cleanup EXIT
"${dc[@]}" build init
"${dc[@]}" up -d --wait --wait-timeout 600 metadata
"${dc[@]}" up -d api processor scheduler
for i in {1..120}; do
    if "${dc[@]}" exec -T api curl -fsS http://localhost:8080/api/v2/monitor/health >/dev/null 2>&1; then
        break
    fi
    sleep 3
done
"${dc[@]}" exec -T api airflow version
"${dc[@]}" exec -T api python /opt/airflow/check_dags.py
executor=$("${dc[@]}" exec -T scheduler airflow config get-value core executor | tail -1)
echo "Executor $executor"
[[ "$executor" == LocalExecutor ]]
"${dc[@]}" exec -T api python /opt/airflow/verify.py
if [[ ${1:-} == --batch ]]; then
    python3 batch_runner.py
fi
docker stats --no-stream --format '{{.Name}} {{.MemUsage}}' $("${dc[@]}" ps -q --status running)
