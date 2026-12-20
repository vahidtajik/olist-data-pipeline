# TASK-316 - Kafka to MongoDB recovery lab

The consumer materializes one immutable document per lifecycle event in
`olist_stream.order_events` on a separate MongoDB instance. The original
PostgreSQL source and the existing order-level MongoDB projection are untouched.
Updating an order document is TASK-317.

## Delivery rules

- Read `olist.orders.lifecycle.v1` in group `olist-mongo-events-v1`. Disable
  automatic commits and automatic offset storage. Start at the earliest
  retained record if no committed position is available.
- Validate the [v1 key and value](kafka.md). Use the event ID as MongoDB
  `_id` and an atomic upsert with `$setOnInsert`. Wait for the local journal
  acknowledgement. A replay with the same content keeps the original.
- Commit the next offset of this partition synchronously. A crash in the
  gap causes redelivery. MongoDB and Kafka do not share a transaction.
  The result is at-least-once delivery with idempotent storage.
- For invalid records and conflicting content under an existing ID, write
  the source topic, partition, offset and reason to
  `olist.orders.lifecycle.v1.dlq`. The key is `topic:partition:offset`.
  Use a [Kafka transaction](https://docs.confluent.io/platform/current/clients/confluent-kafka-python/html/index.html)
  for the dead letter and source offset together. Inspect with read_committed.
  The payload is excluded. Investigate the original before retention expires.
- Infrastructure errors propagate. Fix the outage and restart with the same
  group and data volume. Never advance a position manually to hide a failure.

## Reproduce on synthetic data

Run `bash docker/kafka/smoke.sh` with the [Kafka prerequisites](kafka.md).
The isolated test uses a random project and database password. Its cleanup
removes only the temporary lab stack. The test:

1. Sends the two original probes and seven [producer](producer.md) events.
2. Kills the consumer child with SIGKILL immediately after its first MongoDB
   write. Requires one persisted document and no committed group offsets.
3. Adds an exact duplicate, broken JSON and a conflicting event. Restarts
   with the same group and processes all 12 source records.
4. Requires eight more inserts, two duplicate deliveries (the interrupted
   write and the explicit duplicate), and two committed dead letters. Checks
   all nine documents against the source payloads, each DLQ address and
   reason, and final positions against partition high watermarks.

## Interactive lab

Use a fresh, dedicated project. Keep the generated lab password in the
same shell for subsequent starts. A new password will not update an existing
MongoDB volume. Do not share the value or print expanded Compose config.

```bash
cd docker/kafka
export COMPOSE_PROJECT_NAME=olist-events-lab
export STREAM_PASSWORD="$(openssl rand -hex 24)"
dc=(docker compose -f compose.yaml -f consumer.yaml --profile kafka --profile consume --profile replay)
"${dc[@]}" up -d --wait kafka stream-mongo
bash topics.sh
"${dc[@]}" build producer consumer
"${dc[@]}" run --rm --no-deps -T -v "$PWD/fixture:/data:ro" producer --publish
"${dc[@]}" run --rm --no-deps -T consumer --limit 7
"${dc[@]}" down --timeout 60
```

Omit `--limit` to keep listening. The lab assumes one consumer with a stable
transactional ID, a standalone MongoDB using a disposable admin account and
a single broker. Running another instance with the same transactional ID
can fence the first. The test covers process failure, not volume loss, a
multi-broker outage or downtime beyond Kafka retention.
