# ADR-007: Bronze layer layout (TASK-304)

Status: accepted (2026-12-14); the measurements below are single runs on docker-lab

## Decision
- All nine PostgreSQL tables are copied as they are to Parquet under `$LAKE_URI/bronze/<table>` (569,774 rows). `LAKE_URI` is `file:///lake` (the Compose volume `lake`); an S3 path can replace it later (ADR-004).
- Only `orders` is partitioned, by `purchase_month` (`yyyy-MM`, derived from `order_purchase_timestamp`): the monthly backfill (TASK-312) and the partition-pruning demo (TASK-306) need it. The other tables are small and are written unpartitioned.
- Every run overwrites each table completely, so reruns give the same result.
- `timestamp without time zone` is read with the JDBC option `preferTimestampNTZ=true`, so no value is shifted by a time zone. The session time zone is set to UTC anyway.
- After writing, each table is read back and compared with PostgreSQL: row count, sums of numeric columns (`price`, `freight_value`, `payment_value`, `review_score`) and min/max of every timestamp column as text. Any difference gives exit code 1. The comparison logic is in `spark_jobs/lake_common.py` and is unit-tested.

## Verified (docker-lab, 2026-12-13/14)
Three full runs; every run reconciled all nine tables (0 tables with problems), including a rerun over existing output.

| Table | Parquet files | Size on disk |
|---|---|---|
| customers | 1 | 6,892 KB |
| order_items | 1 | 6,388 KB |
| order_payments | 1 | 3,768 KB |
| order_reviews | 1 | 9,144 KB |
| orders | 25 | 9,464 KB |
| product_category_name_translation | 1 | 16 KB |
| products | 1 | 1,352 KB |
| sellers | 1 | 144 KB |
| zip_code_location | 1 | 392 KB |

Time per table in the latest run, in seconds: customers 18.0, sellers 2.7, products 4.1, translation 3.6, zip_code_location 4.1, orders 12.4, order_items 7.2, order_payments 4.1, order_reviews 2.7 (sum 58.9). The whole `docker compose run` took 5m02s by the wall clock; the gap is not explained.
Memory seen for the Spark container: 866 MiB at the last sample before the monitor stalled, so the peak is at least that. PostgreSQL stayed near 180 MiB and MongoDB between 567 and 736 MiB. CPU percentages were not recorded: they were not trustworthy on this VM.

## Limits and open points
- Each table is read through its own JDBC connection, so there is no single snapshot across tables. This does not matter for the static dataset, but it would for a changing source.
- The first run showed `orders` at 215.9 s and many `RpcEndpointNotFoundException` messages; a later run of the same code took 12.4 s for `orders` with no such message. A monitoring loop on the VM (one `docker stats` sample every 10 s) showed gaps of several minutes between samples, also after the job had finished, so the VM itself stalls at times. The slow run is therefore not treated as a property of the job or of the partitioning, but the cause of the stalls is not proven. All timings in this ADR are single runs on a VM with this problem.
- `orders` has 25 files of about 380 KB each (9,464 KB in total), far below usual Parquet file sizes. TASK-306 measures the effect.
- With about 100,000 rows, partitioning `orders` creates small files; their effect is measured in TASK-306, so the choice is justified, not proven.
- The Parquet compression codec was not checked.