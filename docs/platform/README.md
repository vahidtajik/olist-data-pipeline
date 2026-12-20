# Data Platform docs

Extension of the Olist pipeline: lake, warehouse, orchestration and streaming on the same data. The full batch runs on one VM. Airflow, Kafka, streaming and Delta also have separate CI fixtures.

[TASK-320](quality.md) covers item reconciliation, JSON attempt logs and dbt lineage checks.

[TASK-321](ci.md) explains the CI checks and which data each test uses.

[TASK-322](full-run.md) runs the full Olist batch in an isolated Compose project and records timings and memory.

## Architecture decision records

| ADR | Topic | Decision |
|---|---|---|
| [001](adr/001-architecture.md) | Overall architecture | Postgres -> Spark -> lake (bronze/silver) -> staging -> dbt -> star schema; Airflow; Kafka; isolated Delta lab |
| [002](adr/002-warehouse-dbt-postgres.md) | Warehouse engine (D1) | PostgreSQL + dbt-postgres, own dbt image |
| [003](adr/003-lakehouse-delta.md) | Lakehouse format (D2) | Delta Lake on Spark 4.1.x, confirmed at Stage 5 |
| [004](adr/004-object-storage.md) | Object storage (D3) | Local volume first, S3-compatible store later (MinIO is archived) |
| [005](adr/005-airflow.md) | Orchestration (D4) | Airflow 3.4.1, LocalExecutor, own image |
| [006](adr/006-spark-version-image.md) | Spark version and image (TASK-303) | Spark 4.1.4, official `spark` image, Java 17 |
| [007](adr/007-bronze-layout.md) | Bronze (TASK-304) | Nine Parquet tables, monthly order partitions and reconciliation |
| [008](adr/008-silver.md) | Silver (TASK-305) | Typed Parquet, quality flags and quarantine |

D5 (lab machine and sizes) is recorded in [environment.md](environment.md).


## Status

Stage 0 is on main. Stage 1 runs on the platform branch with local Parquet storage. The Spark profile runs a PostgreSQL JDBC count by default (TASK-303). TASK-304 writes the nine source tables to Bronze, then reconciles counts, selected sums and timestamp ranges. Run it only against a lab lake where overwriting Bronze is intended. See ADR-007 for timings and limitations. TASK-305 validates typed Bronze data, flags anomalies and quarantines invalid records. CI checks a single synthetic order and a corrupted copy. The full docker-lab run retained 569,774 rows, including 1,407 flagged rows, with zero rejects and matching financial totals. See [ADR-008](adr/008-silver.md) for the isolated run and limitations.

[TASK-306 query comparison](benchmarks/README.md) records matching answers and provisional timings. The VM showed two long timer gaps under load. TASK-304b is deferred after both SeaweedFS 4.58 pulls failed on docker-lab. Neither the image nor S3A support has been validated there.

[TASK-307 dimensional model and ERD](warehouse.md) defines four facts and four dimensions. See [TASK-308](staging.md) for staging. [TASK-309](marts.md) builds the marts and reconciles them against staging.

[TASK-310](incremental.md) covers incremental facts, a product snapshot and comparison of all five Phase 1 queries.

[TASK-311](airflow.md) runs a manual Airflow DAG with LocalExecutor and isolated metadata.

[TASK-313](metrics.md) checks DAG imports and dependencies and records per-attempt metrics in PostgreSQL and a CI artifact.

[TASK-312](batch.md) verifies the complete Airflow batch on a synthetic fixture, including failure recovery and a monthly reporting backfill.

[TASK-314](kafka.md) defines the order lifecycle topic and verifies keyed replay after broker recreation.

[TASK-315](producer.md) replays order lifecycle events with seeded ties and accelerated time.

[TASK-316](consumer.md) stores Kafka events in MongoDB and tests consumer recovery after a forced stop.

[TASK-317](order-sync.md) resumes interrupted migrations and refreshes only affected MongoDB orders from PostgreSQL through Kafka.

[TASK-318](streaming.md) computes hourly sales with Spark Structured Streaming and checks recovery and late-data differences.

[TASK-319](lakehouse.md) compares Delta Lake and plain Parquet on updates, history, additive schema changes and compaction.
