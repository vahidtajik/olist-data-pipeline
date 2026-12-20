# TASK-313 - DAG checks and batch metrics

## Before the first trigger

The smoke script runs [check_dags.py](../../docker/airflow/check_dags.py) inside
the same pinned Airflow image as the API. It uses
[DagBag](https://airflow.apache.org/docs/apache-airflow/3.4.1/best-practices.html)
to import both DAGs and fail on import errors, missing or extra tasks, incorrect
edges, a changed retry policy or overlapping batch runs. The existing REST test
then checks execution. Run `bash docker/airflow/smoke.sh` for the DAG checks
and hello. The [batch fixture](batch.md) runs the integration test in CI.

## Read the report

Open the GitHub Actions run and download **batch-metrics** under Artifacts.
The CSV is retained for seven days. It survives the removal of the temporary
PostgreSQL data volume. It contains no credentials or customer details.
The standalone hello UI does not contain this database.

The host creates [olist_ops.pipeline_task_metrics](../../sql/05_pipeline_metrics.sql)
in the isolated **data** database. The run ID is the exact ID sent to Airflow.
The primary key separates attempts within a run. The attempt number counts
requests seen by the runner for a task. Only dispatched operations have rows.
A failed Bronze attempt leaves no invented metrics for downstream tasks.

```sql
SELECT run_id, task_id, attempt, status, rows_in, rows_out,
       round(duration_ms / 1000.0, 2) AS seconds
FROM olist_ops.pipeline_task_metrics
ORDER BY started_at;
```

The runner records `running` before starting work and updates to `success`
or `failed` on completion. A hard interruption can leave a running record.
The monotonic duration includes container startup and count queries. It excludes
scheduler queueing, retries waiting to start and the final acknowledgement.
It measures runner work, so it can differ from the Airflow UI duration.

| Task | rows_in | rows_out |
| --- | --- | --- |
| bronze | PostgreSQL source rows | reconciled Parquet rows |
| silver | Bronze rows | accepted rows, including flagged rows |
| stage | accepted rows | same total after PostgreSQL verification and commit |
| dbt_run | all nine raw tables | four dimensions and four facts combined |
| snapshot | staged products | all product versions, including closed ones |
| dbt_test | NULL | NULL |
| reconcile | baseline result rows | matched warehouse result rows |
| backfill | delivered item rows in the month | zero or one monthly report row |

Counts describe the datasets at each boundary. For example, unchanged records
still appear in the dbt totals even when no facts were rewritten. A test suite
does not transform rows, so it has duration and status only. Failed operations
also have NULL counts. Zero denotes an observed empty result. Compare counts
only where the grain is the same. For Silver, input minus output is quarantine.
