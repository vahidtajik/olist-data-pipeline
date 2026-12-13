# Data Platform docs

Extension of the Olist pipeline: lake, warehouse, orchestration and streaming on the same data. Everything runs on one VM; no claim of large-scale distributed processing.

## Architecture decision records

| ADR | Topic | Decision |
|---|---|---|
| [001](adr/001-architecture.md) | Overall architecture | Postgres -> Spark -> lake (bronze/silver) -> staging -> dbt -> star schema; Airflow; Kafka; Delta later |
| [002](adr/002-warehouse-dbt-postgres.md) | Warehouse engine (D1) | PostgreSQL + dbt-postgres, own dbt image |
| [003](adr/003-lakehouse-delta.md) | Lakehouse format (D2) | Delta Lake on Spark 4.1.x, confirmed at Stage 5 |
| [004](adr/004-object-storage.md) | Object storage (D3) | Local volume first, S3-compatible store later (MinIO is archived) |
| [005](adr/005-airflow.md) | Orchestration (D4) | Airflow 3.4.0, LocalExecutor, own image |
| [006](adr/006-spark-version-image.md) | Spark version and image (TASK-303) | Spark 4.1.4, official `spark` image, Java 17 |

D5 (lab machine and sizes) is recorded in [environment.md](environment.md).


## Status
Stage 0 is done and merged into main (2026-12-13). Stage 1 (Spark and the lake) is in progress: TASK-303 is done (Spark 4.1.4 in Docker Compose profile `spark`, a job reads `orders` from PostgreSQL over JDBC and prints 99,441 rows, the same as PostgreSQL). Nothing else from Spark onward is built yet.


## Before merging to main
- Switch the CI badge in `README.md` from `?branch=platform` to `?branch=main`.
- Run the full from-scratch Docker run on docker-lab (`down -v`, one-command pipeline) and update the docs where behavior changed.