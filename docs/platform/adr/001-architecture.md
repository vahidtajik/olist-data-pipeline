# ADR-001: Data Platform architecture

Status: accepted (2026-12-10)

## Context
Phases 1 and 2 gave a PostgreSQL schema and a MongoDB read model on the Olist dataset (~570k rows, ~100 MB). The Data Platform adds a lake, a warehouse, orchestration and streaming on the same data.

## Decision
```
PostgreSQL (OLTP source, the Docker one)
  -> Spark batch (JDBC)
  -> lake: bronze (raw Parquet) -> silver (typed, deduplicated, quality-checked Parquet)
  -> staging schema in the warehouse database (Spark JDBC write)
  -> dbt (models, tests, docs) -> star schema marts
Airflow orchestrates the batch flow and a monthly backfill.
Kafka streams order lifecycle events to an idempotent consumer (Mongo read model or lake).
Delta Lake tables on top of the lake (last priority).
```
Priority: core = Spark, dbt, Airflow, warehouse modelling. Second tier = Kafka. Third tier = Delta Lake and Spark Structured Streaming.

## Consequences
- Everything runs on one VM with ~100 MB of data. No claim of large-scale distributed processing.
- Each stage is done only when it runs from a fresh clone, has tests, measured numbers and written limitations.
- Detailed choices live in ADR-002 onwards.