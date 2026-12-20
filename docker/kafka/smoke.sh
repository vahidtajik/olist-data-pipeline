#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python3 contract_checks.py
python3 replay_checks.py
export COMPOSE_PROJECT_NAME="olist-kafka-$(openssl rand -hex 8)"
STREAM_PASSWORD=$(openssl rand -hex 24)
export STREAM_PASSWORD
dc=(docker compose -f compose.yaml -f consumer.yaml --profile kafka --profile consume)
cli() {
    local tool=$1
    shift
    "${dc[@]}" exec -T kafka "/opt/kafka/bin/kafka-$tool.sh" --bootstrap-server kafka:9092 "$@"
}
cleanup() {
    code=$?
    trap - EXIT
    if [[ $code != 0 ]]; then "${dc[@]}" logs --tail 45 kafka || true; fi
    "${dc[@]}" down --volumes --timeout 60 || code=1
    exit "$code"
}
"${dc[@]}" config --quiet
trap cleanup EXIT
"${dc[@]}" up -d --wait --wait-timeout 200 kafka
id=$("${dc[@]}" ps -q kafka)
docker image inspect "$(docker inspect "$id" --format '{{.Image}}')" \
    --format 'IMAGE {{json .RepoDigests}} SIZE {{.Size}}'
"${dc[@]}" exec -T kafka /opt/kafka/bin/kafka-topics.sh --version
cli metadata-quorum describe --status
bash topics.sh
bash topics.sh
topic=olist.orders.lifecycle.v1
input=$(python3 check_events.py)
printf '%s\n' "$input" | cli console-producer --topic "$topic" --sync \
    --reader-property parse.key=true --reader-property 'key.separator=|' --command-property acks=all
# Recreate the broker, preserving only the named log volume.
"${dc[@]}" down --timeout 60
"${dc[@]}" up -d --wait --wait-timeout 200 kafka
output=$(cli console-consumer --topic "$topic" --from-beginning --max-messages 2 --timeout-ms 30000 \
    --formatter-property print.key=true --formatter-property 'key.separator=|' \
    --formatter-property print.partition=true --formatter-property print.offset=true)
printf '%s\n' "$output" | python3 check_events.py --verify
"${dc[@]}" --profile replay build producer
"${dc[@]}" --profile replay run --rm --no-deps -T -v "$PWD/fixture:/data:ro" producer \
    --publish --speed 600 --seed 42
cli console-consumer --topic "$topic" --from-beginning --max-messages 9 --timeout-ms 30000 \
    --formatter-property print.key=true --formatter-property 'key.separator=|' \
    --formatter-property print.partition=true --formatter-property print.offset=true |
    python3 replay_checks.py --verify
"${dc[@]}" build consumer
"${dc[@]}" up -d --wait --wait-timeout 180 stream-mongo
"${dc[@]}" run --rm --no-deps -T --entrypoint python \
    -v "$PWD/recovery_checks.py:/app/recovery_checks.py:ro" \
    -v "$PWD/events.json:/app/events.json:ro" \
    -v "$PWD/fixture:/app/fixture:ro" \
    -v "$PWD/producer.py:/app/producer.py:ro" consumer -B /app/recovery_checks.py
docker stats --no-stream --format '{{.Name}} {{.MemUsage}}' "$("${dc[@]}" ps -q kafka)"
