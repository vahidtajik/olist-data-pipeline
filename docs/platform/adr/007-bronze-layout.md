# ADR-007: Bronze layer layout (TASK-304)

Status: accepted (2026-12-14); the measurements below are single runs on docker-lab

## Decision
- All nine PostgreSQL tables are copied as they are to Parquet under `$LAKE_URI/bronze/<table>` (569,774 rows). `LAKE_URI` is `file:///lake` (the Compose volume `lake`); an S3 path can replace it later (ADR-004).
- Only `orders` is partitioned, by `purchase_month` (`yyyy-MM`, derived from `order_purchase_timestamp`): the monthly backfill (TASK-312) and the partition-pruning demo (TASK-306) need it. The other tables are small and are written unpartitioned.
- Every run overwrites each table completely, so reruns give the same result.
- `timestamp without time zone` is read with the JDBC option `preferTimestampNTZ=true`, so no value is shifted by a time zone. The session time zone is set to UTC anyway.
- After writing, each table is read back and compared with PostgreSQL: row count, sums of numeric columns (`price`, `freight_value`, `payment_value`, `review_score`) and min/max of every timestamp column as text. Any difference gives exit code 1. The comparison logic is in `spark_jobs/lake_common.py` and is unit-tested.

## Verified (docker-lab, 2026-12-13/14)
All nine tables reconcile (0 tables with problems), also on a second run. The volume holds 33 Parquet files and 37 MB in total. File counts per table: not recorded yet.

## Limits and open points
- Each table is read through its own JDBC connection, so there is no single snapshot across tables. This does not matter for the static dataset, but it would for a changing source.
- `orders` took 215.9 s, against 3 to 22 s for the other tables, and the log had many `RpcEndpointNotFoundException` messages. The data was correct; the cause is not known yet and is investigated in TASK-306.
- With about 100,000 rows, partitioning `orders` creates small files; their effect is measured in TASK-306, so the choice is justified, not proven.
- The Parquet compression codec was not checked.