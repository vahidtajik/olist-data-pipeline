# TASK-308 | Silver to PostgreSQL and dbt

Use a complete, verified Silver snapshot. Keep the lake unchanged during loading.
The default Spark service mounts the Compose lake. The isolated TASK-305 run
wrote to a different volume. Use a disposable lab stack to test that copy.

## Data flow

1. [stage.py](../../spark_jobs/stage.py) validates column types and rejects empty
   tables for this pinned release. Spark writes nine tables under a unique
   `olist_load_*` schema over JDBC. The source schema `public` is never a target.
2. One PostgreSQL transaction takes an advisory lock, then replaces rows in the
   nine `olist_raw` tables. This preserves existing dbt views. It checks row
   counts, flagged row counts, duplicate keys and sums for prices, freight and
   payments before commit. Failures roll back the published refresh. Budget disk
   for the private copy and WAL. A hard kill can leave a private schema for inspection.
3. [dbt](../../dbt/dbt_project.yml) creates nine explicit-column views in
   `olist_staging`. Check key uniqueness and nulls, row counts and financial sums.
   Staging retains the source grain, timestamps, resolved category and quality flags.
   The four dimensions and four facts are separate work in TASK-309.

## Run

Use the lab database and dedicated schemas. This is a full refresh. Verify the
lake and database selection before starting. The lab user needs CREATE on the
database. Use the existing Compose environment, including the Mongo variables
required at configuration time. No credentials are baked into the image.

```bash
docker compose up -d --wait db
docker compose --profile dbt build dbt
docker compose --profile dbt run --rm --no-deps dbt --version
docker compose --profile spark run --rm --no-deps spark /opt/spark/bin/spark-submit --master 'local[2]' /opt/spark/jobs/stage.py
docker compose --profile dbt run --rm --no-deps dbt build
```

Rebuild the dbt image after model edits. The project pins dbt-core 1.12.8 and
dbt-postgres 1.11.0. Transitive packages are resolved at build time.
The CI fixture runs Silver, loads it, builds the views, refreshes the same
source again and retests the existing views. A successful CI run is evidence
for the synthetic fixture only.

## Full release check on docker-lab

On 2026-12-16 the isolated run of commit `54cec81` mounted the TASK-305
Silver volume read-only. Spark 4.1.4 loaded all nine tables into a disposable
PostgreSQL database. The row counts matched the release for every table.
Of 569,774 rows, 1,396 orders and 11 payments carried quality flags.

dbt Core 1.12.8 with dbt-postgres 1.11.0 built all nine staging views and
passed 23 data tests with no failures, warnings or skips. Separate SQL
queries against the views matched the [Phase 1 definitions](../../sql/02_analysis.sql)
and the [warehouse design](warehouse.md).

| Check | Observed |
|---|---:|
| Order rows after joining customers by customer_id | 99,441 |
| Orders with quality flags after that join | 1,396 |
| Distinct customer_unique_id values | 96,096 |
| Payment rows | 103,886 |
| Sum of all payments | BRL 16,008,872.12 |
| Sum of item prices for delivered orders, excluding freight | BRL 13,221,498.11 |

Payment totals and delivered item revenue have different definitions. Use
the order header to select delivered items. Joining items directly to payments
can duplicate both measures.

This verifies a full load and view build. The refresh over existing views
was tested separately in [CI](https://github.com/vahidtajik/olist-data-pipeline/actions/runs/49832375783)
with synthetic data. The lab log had a gap of over five minutes during
the tests. The cause was not isolated, so this run provides no timing baseline.
The temporary database is disposable. Run the load and build again in the
target lab environment before creating marts.
