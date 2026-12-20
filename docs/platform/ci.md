# TASK-321 - Continuous integration

[CI](../../.github/workflows/ci.yml) runs on pushes, pull requests and manual
dispatch. A new run on the same ref cancels its predecessor. Inspect the first
failed step in Actions. A skipped dependent job provides no test result.

## Fast checks

Ruff and pytest run independently. All seven smoke jobs wait for both.
Pytest discovers new unit tests under tests automatically. The two full-data
suites (test_data_quality and test_mongo_migration) need a populated release.
The PostgreSQL snapshot test runs in Compose. Three MongoDB checks skip when
MONGO_HOST is absent and run against the isolated MongoDB service in Compose.

## Compose smoke test

1. Validate the Spark and dbt profiles, build the app, start disposable
   PostgreSQL and MongoDB services and load a synthetic order.
2. Build the dbt image and run a clean parse before starting Spark. This
   checks project configuration and references without materializing tables.
3. Build Spark, reconcile Bronze, exercise Silver with clean and damaged
   input and load the staging sources.
4. Compile with full_release enabled so the release-only SQL is rendered too.
   Compilation can inspect database metadata. It does not verify result values.
5. Run dbt build with the default fixture settings. The one-order sample
   cannot satisfy full-release totals. Check lineage, refresh the source,
   repeat tests and compare incremental results with a full refresh.

The other jobs exercise Airflow, batch recovery, Kafka, MongoDB sync,
streaming and Delta Lake. CI builds temporary images on GitHub runners.
It does not publish images or deploy to docker-lab. Run full-release checks
separately before reporting actual release metrics.
