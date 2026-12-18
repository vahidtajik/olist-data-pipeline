# TASK-312 - Airflow batch lab

## How to reproduce

Run the CI workflow on the platform branch and inspect the **batch-smoke**
job. It starts with a fresh Compose project, seeds one synthetic order using
`tests/ci_smoke.py`, builds the Spark and dbt images, stops MongoDB, and
calls `bash docker/airflow/smoke.sh --batch`. The CI-only verifier renames a
fixture table to exercise failure handling. Never point it at a shared database.

The plain [Airflow smoke test](airflow.md) still runs hello only. Triggering
`olist_batch` in a standalone UI without a runner will time out. This is a
single-scheduler integration lab, with no production schedule or persistent
worker. No full-data run on docker-lab is implied.

## Execution boundary

The LocalExecutor task creates a unique request directory inside the
scheduler's /tmp. The host runner polls that container and acknowledges
completion by creating a result directory. Only the eight fixed operations
below can be dispatched. Requests carry a random attempt ID and a validated
purchase month. No command string, SQL fragment, host path or credential is
accepted from the DAG. The scheduler has no Docker socket or Olist database
credentials. The host running the workflow must be trusted with Docker access.

| Task | Success condition |
| --- | --- |
| bronze | All nine PostgreSQL tables match the Parquet checks |
| silver | Spark finishes typing, flagging and quarantine |
| stage | All nine accepted tables commit in a single transaction |
| dbt_run | Views, dimensions and incremental facts build |
| snapshot | Product history is updated before its consistency test |
| dbt_test | dbt tests pass |
| reconcile | Five Phase 1 query pairs match using EXCEPT ALL in both directions |
| backfill | The requested purchase month is replaced in a transaction |

The DAG accepts `{"month": "2018-01"}`. Only the final reporting table
`olist_staging_marts.monthly_sales` is scoped to this month. Earlier tasks
process the complete source because the incremental facts prune missing keys.
Filtering incoming orders to one month would remove other periods. The SQL
counts distinct delivered orders and sums item prices without joining payments
or reviews. A month with no delivered items leaves no row.

## Recovery drill

1. Verify all eight task states and the January row (one order, 10.25) and
   one product history row.
2. Hide the disposable orders table. Require two failed Bronze attempts, an
   `OLIST ALERT` log entry and seven downstream tasks marked upstream_failed.
3. Restore the table in a finally block. Run the full DAG again and compare
   the report and product history. The job checks the actual task states
   through the API. The independent incremental test covers late corrections.

One retry follows a ten-second delay. Each task has a 25-minute limit.
A runner crash can interrupt an operation before acknowledgement. The
request directories are ephemeral and the runner does not resume after a
restart. Discard the isolated environment after an interrupted test.

## Verified result

[CI run 50321407182](https://github.com/vahidtajik/olist-data-pipeline/actions/runs/50321407182)
passed all five jobs. Both successful DAG runs reported 17 models, one
snapshot, 88 passing dbt tests and five matching queries. The missing source
produced two Bronze alerts between successes. Each successful run returned
`2018-01-01|1|10.25`. These figures describe the synthetic fixture.
