# ADR-002: Warehouse engine for dbt (D1)

Status: accepted (2026-12-10)

## Context
dbt needs a warehouse engine. Options: PostgreSQL with dbt-postgres, or Spark SQL with dbt-spark.

## Decision
PostgreSQL in a separate schema, with dbt-postgres, in its own dbt image (not mixed with the Airflow image).

## Why
- Simple and verifiable on one VM; the Postgres container already exists.
- dbt skills (models, tests, docs, incremental, snapshots) do not depend on the engine.
- dbt-spark would need an extra Spark Thrift server and more RAM for no gain in dbt depth.

## Versions
dbt's own compatible-track list showed dbt-core 1.12.x with dbt-postgres 1.11.0 and dbt-spark 1.10.3 (checked 2026-12-10). Not yet installed: pin the exact versions after `pip install` works in the image (TASK-308).

## Limits
PostgreSQL is a row-store, not a columnar cloud warehouse. At ~100 MB this is fine; no claim about warehouse-scale performance.