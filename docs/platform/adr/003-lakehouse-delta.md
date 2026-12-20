# ADR-003: Lakehouse table format (D2)

Status: accepted for the isolated [TASK-319 experiment](../lakehouse.md)

## Context
Options: Delta Lake or Apache Iceberg on Spark.

## Decision
Delta Lake, with Spark 4.1.x as the target Spark line (Spark 4.2 was only a preview in May 2026; by December 2026 Spark 4.2.1 and 4.3.0 are released, see ADR-006).

## Why
- Delta docs list Delta 4.2.x and 4.3.x as compatible with Spark 4.0.x and 4.1.x.
- Iceberg 1.11.0 supports Spark 4.1, but an open GitHub issue (#16856) reports its Spark 4.1 runtime jar failing without Flink classes. Not checked whether it is fixed.

## Requirements and limits
- Use the Java 17 Spark 4.1.4 image from ADR-006 with the Spark 4.1 build of Delta Lake 4.3.1.
- Do not assume Delta UniForm (Iceberg-readable output) on Spark 4.1: the Delta 4.2.0 notes said it was supported only for Spark 4.0.
- With ~100 MB the benefit is mostly demonstrative; claim it on the resume only if the MERGE, time travel and schema-evolution demos really run.