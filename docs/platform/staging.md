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
