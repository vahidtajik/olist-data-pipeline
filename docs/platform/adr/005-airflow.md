# ADR-005: Airflow version and executor (D4)

Status: accepted and tested in CI, 2026-12-18 (TASK-311)

## Context

The original plan considered 3.4.0. We pinned the 3.4.1 patch release by
tag and digest in a separate Dockerfile. The official [Compose example](https://airflow.apache.org/docs/apache-airflow/3.4.1/howto/docker-compose/index.html)
includes a broker and Celery workers. This lab runs on a single VM.

## Decision

- [LocalExecutor](https://airflow.apache.org/docs/apache-airflow/3.4.1/core-concepts/executor/local.html)
  runs tasks on the scheduler host. One task slot limits concurrent memory
  demand and avoids a separate worker and broker. A heavy task could still
  exhaust the scheduler's memory.
- A dedicated Compose project provides PostgreSQL 17 for metadata, a one-shot
  migration, API server, DAG processor and scheduler. The hello DAG needs
  no triggerer. The dbt image stays independent (ADR-002).
- [SimpleAuthManager](https://airflow.apache.org/docs/apache-airflow/3.4.1/core-concepts/auth-manager/simple/index.html)
  is for this isolated lab only. Bind the API to loopback and supply fresh
  lab credentials through the environment. Docker administrators can inspect
  container environments. Never reuse production credentials.
- [Test procedure and results](../airflow.md). Check memory before combining
  services. A post-run reading cannot establish peak RAM under Spark load.

## Batch execution (TASK-312)

A [disposable host runner](../batch.md) launches a fixed list of operations
in separate containers. Only one task runs at a time. The scheduler never
mounts the Docker socket. The runner depends on the single LocalExecutor
scheduler and cannot be reused unchanged for distributed workers. Measure
VM capacity before running this combined profile on docker-lab.
