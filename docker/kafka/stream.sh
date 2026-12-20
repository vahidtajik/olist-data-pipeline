#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
job=hourly_sales
if [[ ${1:-} == --ci-interrupt ]]; then
    [[ ${GITHUB_ACTIONS:-} == true && ${COMPOSE_PROJECT_NAME:-} =~ ^olist-stream-ci-[0-9]+-[0-9]+$ ]]
    job=check_stream_restart
    shift
fi
docker compose -f docker-compose.yml -f compose.streaming.yaml --profile kafka --profile spark \
    run --rm --no-deps -T spark /opt/spark/bin/spark-submit --master 'local[2]' \
    --conf spark.ui.enabled=false --conf spark.jars.ivy=/lake/ivy \
    --repositories https://repo.maven.apache.org/maven2 \
    --packages org.apache.spark:spark-sql-kafka-0-10_2.13:4.1.4 \
    "/opt/spark/jobs/$job.py" "$@"
