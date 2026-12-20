# TASK-314 - Kafka order lifecycle lab

One Apache Kafka 4.4.0 JVM process serves as broker and KRaft controller.
The [Compose profile](../../docker/kafka/compose.yaml) has a separate project,
a named data volume and no published ports. Clients on its Compose network
use `kafka:9092`. Plaintext is limited to this isolated lab. Replication
factor one offers no broker failover. Recreating a container with its volume
tests local persistence only. No ZooKeeper or production customer data is
required.

## Run

From the repository root on a Linux Docker host with Compose v2, Bash,
OpenSSL and Python 3.11 in a disposable environment:

```bash
python3 -m pip install jsonschema==4.25.1
bash docker/kafka/smoke.sh
```

The smoke test creates a unique project, checks topic settings, publishes two
synthetic events, recreates the broker with the same volume, and compares the
consumed keys, values, partitions and offsets. Its exit trap removes only that
project and its volumes. The fixtures exercise the Kafka console tools.
The dataset replay producer belongs to TASK-315.

For an interactive session use a separate project. From the repository root:

```bash
cd docker/kafka
export COMPOSE_PROJECT_NAME=olist-stream-lab
docker compose --profile kafka up -d --wait
bash topics.sh
docker compose --profile kafka exec -T kafka /opt/kafka/bin/kafka-metadata-quorum.sh --bootstrap-server kafka:9092 describe --status
docker compose --profile kafka down --timeout 60
```

The last command stops the lab and preserves the named volume. Keep the same
cluster ID with that volume. Topic creation is repeatable and fails on
configuration drift. Automatic topic creation is disabled.

## Topic and ordering

| Property | Decision |
| --- | --- |
| Topic | `olist.orders.lifecycle.v1` |
| Key | UTF-8 bytes of the exact lower-case order_id, with no JSON quotes |
| Partitions | 3, allowing up to three active partition readers per consumer group |
| Replicas / minimum in-sync replicas | 1 / 1 for this single broker |
| Cleanup | delete after a seven-day replay window (604800000 ms), hourly segment roll |
| Kafka timestamp | LogAppendTime, keeping historical replay independent of source dates |

Retention is segment-based. Deletion is asynchronous. Compaction by order ID
would discard earlier lifecycle events. Use the same keyed partitioner for
all producers and keep the partition count fixed for v1. Changing the count
can move a key. Kafka orders records within a partition. The producer must
emit events in the intended order, including a deterministic tie-break when
source timestamps coincide. No global order or exactly-once claim is made.

## JSON value contract

See the [JSON Schema](../../docker/kafka/lifecycle-v1.schema.json),
[samples](../../docker/kafka/events.json) and [cross-field checks](../../docker/kafka/check_events.py).
Each UTF-8 object contains schema_version 1, order_id, event_type, occurred_at
and event_id. The key must match order_id. Source timestamps are naive
PostgreSQL timestamps encoded as `YYYY-MM-DDTHH:MM:SS` without an invented
UTC offset. Skip missing lifecycle timestamps. Preserve anomalies for analysis.

| event_type | Source of occurred_at | Required extra fields |
| --- | --- | --- |
| created | orders.order_purchase_timestamp | none |
| approved | orders.order_approved_at | none |
| shipped | orders.order_delivered_carrier_date | none |
| delivered | orders.order_delivered_customer_date | none |
| reviewed | order_reviews.review_answer_timestamp | review_id, review_score (1-5) |

A review represents the customer's response. Multiple reviews can refer to
one order. Use `order_id:reviewed:review_id` for a review and
`order_id:event_type` otherwise. Replaying the same event retains its ID.
V1 models immutable observations from a fixed dataset. Corrections would need
a revision policy. Introduce a new topic version for breaking changes.

## Verification

[Initial CI evidence](https://github.com/vahidtajik/olist-data-pipeline/actions/runs/50613486472)
showed leader 1, three partitions and both events on partition 0 at offsets 0 and 1.
The partition number is sample-specific. The [environment notes](environment.md)
record the image digest and memory observation. No VM measurement was made.

References: [Apache single-node example](https://github.com/apache/kafka/blob/4.4.0/docker/examples/docker-compose-files/single-node/plaintext/docker-compose.yml)
and [Kafka topic configuration](https://kafka.apache.org/44/configuration/topic-configs/).
