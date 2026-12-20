# TASK-317 - Resumable migration and order refresh

PostgreSQL owns the current state. The MongoDB orders collection is a
projection keyed by order_id. [Lifecycle events](consumer.md) describe
historical observations. A separate Kafka topic carries refresh requests
for corrections and deletes that cannot be represented by those observations.

## Resume a full migration

In the configured app environment use a fresh checkpoint name for each run:

```bash
python src/olist_pipeline/migrate_to_mongo.py --checkpoint initial-v1 --batch-size 500
```

After an interruption, correct the cause and run:

```bash
python src/olist_pipeline/migrate_to_mongo.py --checkpoint initial-v1 --resume --batch-size 500
```

Each journal-acknowledged batch advances the cursor in
`migration_checkpoints` only if no transforms or writes failed. A failed
unordered batch may have written some complete documents. Resume replays the
whole unconfirmed batch using replacement upserts. The checkpoint and all
documents are not one transaction. Readers may see mixed batch versions.
A completed cursor cannot be reused. A new collection UUID or changed
PostgreSQL database name or orders table OID invalidates the old cursor.
Keep the same source instance. Do not mix checkpoint runs with a drop, limit
or another writer. Without checkpoint options the original CLI is unchanged.

Each process opens a new repeatable-read snapshot. For a changing source,
install capture before the initial copy and drain all queued changes after
the copy finishes. Otherwise keep the source fixed across restarts. Never
run bulk and incremental writers concurrently.

## Dedicated lab

Use an isolated Compose project with the usual app environment variables
and an initialized PostgreSQL schema. Install triggers only where intended.
The commands below modify the selected lab database.

```bash
dc=(docker compose -f docker-compose.yml -f compose.sync.yaml --profile kafka)
"${dc[@]}" build app
"${dc[@]}" up -d --wait db mongo kafka
"${dc[@]}" exec -T kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9092 \
  --create --if-not-exists --topic olist.orders.refresh.v1 --partitions 3 --replication-factor 1
sync_order() {
  "${dc[@]}" run --rm --no-deps -T app python -m olist_pipeline.order_sync "$@"
}
sync_order install
```

The install command applies [the outbox DDL](../../sql/06_order_outbox.sql).
Insert, update and delete triggers on orders, items, payments and reviews
enqueue the affected order IDs in the same transaction. A moved child also
enqueues its old parent. A rollback leaves no notification. After bootstrapping
the projection and making an order change, use:

```bash
sync_order publish
sync_order consume --limit 1
```

Publish drains currently visible pending rows. Consume takes a bounded count
of notifications and fails after 60 seconds without a message. Use the number
pending for the consumer group, including any backlog. These commands are
manual lab jobs. No daemon is installed.

The Kafka key is the order ID. The JSON value carries event_id and order_id.
A relay crash between acknowledgement and marking a row published can cause
redelivery. Every notification re-reads the current order and its related
rows under a consistent snapshot. One atomic replace refreshes the complete
document, or a delete removes a missing order. The consumer commits only
after journal acknowledgement. Use one relay and one projection writer.
A bad notification stops consumption for investigation. Changes to shared
customer, product, translation or seller attributes, TRUNCATE and schema
resets require separate reconciliation. Published outbox rows need a retention
policy for longer deployments.

## Verification

The [sync-smoke drill](../../tests/ci_order_sync.sh) uses fresh volumes and
synthetic credentials. It kills only the job's MongoDB between batches,
forces a real validator rejection, checks checkpoint positions, compares
all nested documents with PostgreSQL, verifies rollback and processes
two updates for one order and a deletion through Kafka. It does not simulate
a multi-node failover or guarantee a globally atomic migration.
