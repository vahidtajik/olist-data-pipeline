# TASK-318 - Hourly sales from Kafka with Spark Structured Streaming

## What is counted

For a fixed Olist replay, count delivered orders with items by **purchase**
hour and sum their item prices in BRL. A purchase at 11:00 belongs to
[11:00,12:00). Shipping and payments are excluded. The query uses the
[existing sales definition](../../sql/03_warehouse.sql) at hourly grain.

[The job](../../spark_jobs/hourly_sales.py) reads keyed v1 `created` records
from `olist.orders.lifecycle.v1`. A static JDBC lookup first aggregates
items by order and selects delivered orders. The stream checks the key,
event type, version, ID and purchase timestamp before counting. Invalid or
unmatched records are filtered. This job does not publish dead letters.
A set of (order_id, decimal amount) pairs in each window handles repeated
purchases under the immutable lookup assumption. Memory grows with the
number of distinct orders in open windows.

This is a historical replay with final status known. For live transactions
a purchase may not yet be delivered. A static lookup would miss later
changes. Use the same source snapshot throughout a run and across restarts.
The source timestamps have no timezone. UTC is a consistent Spark parsing
convention that preserves the source wall clock, not a timezone conversion.

A separate calculation on the full local CSV files found 96,478 delivered
orders with items, 12,024 nonempty hours and BRL 13,221,498.11. Eight
delivered orders had no delivery timestamp and six canceled orders had one.
Counting delivery timestamps would yield 96,476. These figures are an
independent reference, not a full-scale streaming benchmark.

## Run in a dedicated lab

Use Docker Compose v2 on Linux with the existing app environment variables,
a populated, isolated PostgreSQL snapshot and its matching CSVs. Use one
Compose project for the database, Kafka, producer and Spark. Do not combine
this profile with Airflow on a small VM. The first Spark run needs Maven
access for the [Kafka connector](https://spark.apache.org/docs/4.1.4/streaming/structured-streaming-kafka-integration.html)
matched to Spark 4.1.4 and Scala 2.13.

```bash
export COMPOSE_PROJECT_NAME=olist-hourly-lab
dc=(docker compose -f docker-compose.yml -f compose.streaming.yaml --profile kafka --profile spark)
"${dc[@]}" build spark
"${dc[@]}" up -d --wait db kafka
bash docker/kafka/topics.sh
```

Confirm that the source tables in this project's database are loaded.
A new empty project needs the source import first. Use the [producer](producer.md) with the same project and snapshot.
In the same shell, replay once on an empty topic, then drain the backlog:

```bash
"${dc[@]}" --profile replay build producer
"${dc[@]}" --profile replay run --rm --no-deps -T -v "$PWD/data/raw/olist:/data:ro" producer --publish
bash docker/kafka/stream.sh --available-now
"${dc[@]}" exec -T db psql -U "$DB_USER" -d "$DB_NAME" -c \
  'SELECT * FROM olist_stream.hourly_sales ORDER BY window_start DESC LIMIT 10'
```

Omit `--available-now` to keep polling every 30 seconds. To stop the lab
while retaining data use `"${dc[@]}" down --timeout 60` after stopping the
query. Never reset just the sink, Kafka log or checkpoint. For a fresh replay
create a fresh project with a new copy of the source data.

## Recovery boundaries

- One writer, one checkpoint at `/lake/checkpoints/hourly-sales-v1`, one
  PostgreSQL result table. Spark resumes offsets and aggregation state from
  its checkpoint. Starting offsets only affect a new query.
- An event-time watermark trails the largest matched purchase time by two
  hours. Update mode publishes provisional totals, including the last open
  hour. Expired state is removed when event time advances. Old arrivals may
  be dropped. Upstream replay order and partition skew matter.
- Each [foreachBatch](https://spark.apache.org/docs/4.1.4/streaming/apis-on-dataframes-and-datasets.html)
  callback can run more than once. The driver collects only changed window
  totals and writes them in one PostgreSQL transaction. An upsert replaces
  the total only for a newer batch ID. No amounts are added to prior totals.
  The retry guard is valid within this checkpoint lineage. This does not
  guarantee end-to-end exactly-once delivery across arbitrary resets, changes
  to the source snapshot or Kafka retention loss.
- The [CI drill](../../tests/ci_streaming.sh) interrupts the callback just
  after the PostgreSQL commit. It restarts twice using the same volume,
  checks the unchanged row version, verifies a duplicate, a multi-item order,
  an hour boundary, a canceled order and a late purchase, then verifies
  that an expired window does not reopen.

## Reconcile the result

After a replay, run the [independent SQL comparison](../../sql/07_compare_hourly.sql)
against the same frozen source. An empty result means matching counts and
amounts for every hour. Investigate differences before using the report.
An event outside the allowed lateness may require a batch correction.

```bash
"${dc[@]}" exec -T db psql -X -v ON_ERROR_STOP=1 -U "$DB_USER" -d "$DB_NAME" < sql/07_compare_hourly.sql
```

The [first streaming test](https://github.com/vahidtajik/olist-data-pipeline/actions/runs/50630500727)
replayed batch 0 and produced these synthetic totals after recovery:

| Hour | Orders | BRL |
| --- | ---: | ---: |
| 10:00 | 2 | 12.90 |
| 11:00 | 1 | 5.00 |
| 14:00 | 1 | 6.00 |

The final micro-batch read one event and reported one dropped by the watermark.
This intentionally leaves the 10:00 window short by one order worth BRL 90.00
relative to the complete fixture. CI checks that the comparison exposes it.
