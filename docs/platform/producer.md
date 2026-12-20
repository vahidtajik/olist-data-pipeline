# TASK-315 - Olist lifecycle producer

[producer.py](../../docker/kafka/producer.py) turns a fixed Olist snapshot into
the [v1 topic contract](kafka.md). It accepts the original orders and order
reviews CSV files, plain or gzip (gzip wins if both are present). The Docker
build context excludes all inputs. No customer names or review text are sent.

## Local preview

From the repository root with Python 3.11, no Kafka connection required:

```bash
python docker/kafka/producer.py --data data/raw/olist --seed 42
```

The full local preview produced 492,080 events from 99,441 orders and 99,224
reviews. Counts were 99,441 created, 99,281 approved, 97,658 shipped, 96,476
delivered and 99,224 reviewed. This preview serializes events without sending.

## Publish only to a dedicated lab

On Linux with Docker Compose and the Olist files readable by UID 10001:

```bash
cd docker/kafka
export COMPOSE_PROJECT_NAME=olist-stream-lab
docker compose --profile kafka up -d --wait
bash topics.sh
docker compose --profile replay build producer
docker compose --profile replay run --rm --no-deps -T \
  -v "$PWD/../../data/raw/olist:/data:ro" producer --publish --seed 42 --speed 86400
docker compose --profile kafka down --timeout 60
```

Speed 86400 maps one source day to one second. Zero skips intentional waits.
Timing uses an absolute monotonic deadline to avoid accumulating send delays.
A slow producer can fall behind. The producer sorts the snapshot in memory
before sending. It orders by source timestamp, with a seeded rank across
orders sharing a timestamp. Reruns assume identical source rows and file order.
Within one order, ties use created, approved, shipped, delivered, reviewed,
then review ID. Anomalous timestamps retain their actual chronological order.
Missing optional timestamps do not generate events.

The producer uses order_id as its key, requires all in-sync replicas to
acknowledge, enables Kafka producer idempotence and checks delivery callbacks
and pending messages on flush. One broker still provides no failover.
Rerunning the command intentionally appends events with the same event IDs.
A partial publish can leave a prefix in Kafka. Consumers must handle duplicates.

## Verification

Run the [Kafka smoke test](kafka.md) from the repo root. The deterministic
clock test uses no real sleeps. Integration sends seven synthetic events with
two keys at 600x, checks delivery acknowledgements and consumes the topic.
The comparison checks full payloads, per-key partition stability and increasing
offsets. The test skips the two persistence probes already verified in TASK-314.
It does not require any real dataset in GitHub Actions.
