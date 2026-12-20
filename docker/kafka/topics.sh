#!/usr/bin/env bash
# Create once and check existing settings without silently altering the topic.
set -euo pipefail
cd "$(dirname "$0")"
topics=(docker compose -f compose.yaml --profile kafka exec -T kafka
        /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9092)
ensure_topic() {
    local topic=$1 partitions=$2
    "${topics[@]}" --create --if-not-exists --topic "$topic" --partitions "$partitions" --replication-factor 1 \
      --config cleanup.policy=delete --config retention.ms=604800000 --config segment.ms=3600000 \
      --config message.timestamp.type=LogAppendTime
    description=$("${topics[@]}" --describe --topic "$topic")
    echo "$description"
    for setting in "PartitionCount: $partitions" 'ReplicationFactor: 1' 'cleanup.policy=delete' \
      'retention.ms=604800000' 'segment.ms=3600000' 'message.timestamp.type=LogAppendTime'; do
        if [[ "$setting" == *"="* ]]; then
            tr ',[:space:]' '\n' <<< "$description" | grep -Fx "$setting" >/dev/null
        else
            grep -Eq "${setting}([[:space:]]|$)" <<< "$description"
        fi || { echo "Missing $setting" >&2; exit 1; }
    done
}
ensure_topic olist.orders.lifecycle.v1 3
ensure_topic olist.orders.lifecycle.v1.dlq 1
