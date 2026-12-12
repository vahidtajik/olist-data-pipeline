# ADR-005: Airflow version and executor (D4)

Status: accepted for planning (2026-12-10); versions pinned in TASK-311

## Context
The official Airflow docs (stable = 3.4.0, checked 2026-12-10) describe a Docker Compose quick-start that runs CeleryExecutor with Redis as broker and PostgreSQL. In Airflow 3 the services are split: scheduler, dag-processor, api-server, worker, triggerer. The docs ask for at least 4 GB RAM for Docker (ideally 8 GB) and say the compose file is for learning, not production.

## Decision
- Airflow 3.4.0, in its own image built FROM `apache/airflow:3.4.0`, following the official docs and constraints. Pin the exact tag only after the pull and `airflow version` succeed.
- LocalExecutor, because one VM gains nothing from Celery workers and Redis. Not yet verified for 3.4.0: confirm in the executor docs and with a real run (TASK-311). Fallback: CeleryExecutor.
- Metadata in a database separate from the Olist data.
- Admin credentials from `.env` (not in Git). The official default `airflow`/`airflow` is never used.
- dbt keeps its own image (ADR-002); Airflow does not share its Python environment.

## Open question (TASK-312)
How Airflow runs Spark and dbt jobs that live in other containers. Mounting the Docker socket is a known security risk; decide with evidence.

## Limits
Airflow is a heavy profile: run it with `core` only, not together with Spark or Kafka. Memory will be measured with `docker stats --no-stream` and recorded in `environment.md`.