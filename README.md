# Olist e-commerce data platform

[![CI](https://github.com/vahidtajik/olist-data-pipeline/actions/workflows/ci.yml/badge.svg?branch=platform)](https://github.com/vahidtajik/olist-data-pipeline/actions/workflows/ci.yml)

How do you keep a sales report correct when an order has several items,
payments and reviews? This project follows 99,441 Brazilian e-commerce
orders from CSV files through PostgreSQL, a MongoDB read model and a
Spark and dbt warehouse. All five reports matched the original SQL in a [17 min 03 s VM run](docs/platform/environment.md#full-batch-rehearsal).

For your **first run on Linux**, follow the [clean-checkout guide](docs/platform/full-run.md)
to download the dataset and prepare the nine input files. From the checkout
root, use the path to your extracted CSVs in the first command.

```bash
bash scripts/prepare_data.sh "$HOME/Downloads/olist"
bash scripts/full_run.sh
```

The batch creates fresh databases and removes them on exit. For a persistent
local lab, use the [core setup](#run-the-core-services-with-docker).
Without the dataset, run `bash tests/ci_prepare_data.sh` and
`bash tests/ci_full_run.sh` to test preparation and control flow with a
simulated Docker client. [CI](docs/platform/ci.md) also runs real containers
with synthetic data.

**Dataset:** Brazilian E-Commerce Public Dataset by Olist (9 CSV files, about
1.5 million rows in total, mostly in `geolocation`).
**License:** CC BY-NC-SA 4.0 (non-commercial, learning/portfolio use). Raw data
is not redistributed in this repository.

## What this project demonstrates

- Profiling raw data before designing anything (shape, nulls, key uniqueness,
  anomalies), documented in `docs/data_source.md`.
- Schema design from evidence, not from a template: composite keys, deliberate
  absence of some foreign keys, `CHECK` constraints (see `docs/erd_design.md`).
- A repeatable ETL script that loads 9 tables in dependency order.
- Automated data-quality tests (pytest) that encode the findings from profiling.
- Analytical SQL that avoids the traps found in the data.
- A MongoDB read model: one document per order, built by an idempotent batched
  migration from PostgreSQL (see `docs/mongodb/`).
- An experiment comparing PostgreSQL and MongoDB on three read use cases, with
  the results reported as they came out (`docs/mongodb/sql_vs_mongodb.md`).

## Architecture

```mermaid
flowchart TD
    csv["9 compressed CSV files"] --> load["Python and pandas"]
    load --> pg[("PostgreSQL 17")]
    pg --> quality["pytest quality checks"]
    quality --> mongo[("MongoDB order documents")]
    pg --> bronze["Spark JDBC to Bronze Parquet"]
    bronze --> silver["Silver validation and flags"]
    silver --> stage["PostgreSQL staging"]
    stage --> marts["dbt snapshots and star schema"]
    pg --> check["Compare five SQL reports"]
    marts --> check
    subgraph labs["Separate integration tests"]
        af["Airflow LocalExecutor"] --> fixture["Batch fixture and retries"]
        events["Historical replay"] --> kafka["Kafka lifecycle events"]
        kafka --> stream["Spark hourly sales"]
        kafka --> log[("MongoDB event log")]
        outbox["PostgreSQL outbox"] --> refresh["Kafka refresh requests"]
        refresh --> projection[("Order projection")]
        delta["Delta Lake"] --> demo["Compare updates with Parquet"]
    end
```

The full batch uses the upper data path. The independent labs use small
fixtures so a crash or late record has a predictable result. The Spark
lake uses a local named volume. Each stage runs on one host.

| Explore | Evidence |
|---|---|
| Run the batch | [Runbook](docs/platform/full-run.md) / [Measured resources](docs/platform/environment.md#full-batch-rehearsal) |
| Understand the model | [Warehouse ERD](docs/platform/warehouse.md) / [Architecture decisions](docs/platform/README.md#architecture-decision-records) |
| Compare engines | [Spark, pandas and PostgreSQL](docs/platform/benchmarks/README.md) / [PostgreSQL and MongoDB](docs/mongodb/sql_vs_mongodb.md) |
| Check recovery | [Airflow](docs/platform/batch.md) / [Order sync](docs/platform/order-sync.md) / [Late events](docs/platform/streaming.md) |
| Inspect CI | [Test scope](docs/platform/ci.md) / [Quality and lineage](docs/platform/quality.md) / [Delta lab](docs/platform/lakehouse.md) |

## Data model

![ERD](docs/erd.png)

9 tables, 6 foreign keys, 3 composite primary keys.

| Table | Rows | Primary key |
|---|---|---|
| customers | 99,441 | customer_id |
| sellers | 3,095 | seller_id |
| products | 32,951 | product_id |
| product_category_name_translation | 71 | product_category_name |
| zip_code_location | 19,015 | zip_code_prefix |
| orders | 99,441 | order_id |
| order_items | 112,650 | (order_id, order_item_id) |
| order_payments | 103,886 | (order_id, payment_sequential) |
| order_reviews | 99,224 | (review_id, order_id) |

`orders` is the center. `order_items`, `order_payments` and `order_reviews`
reference it; `order_items` also references `products` and `sellers`.

## Key design decisions (all backed by data)

1. **Zip codes are `VARCHAR(5)`.** Read as integers, leading zeros are lost
   (about 24% of customer rows and 33% of seller rows have 4-digit prefixes).
   The ETL reads them as strings and left-pads to 5 digits.
2. **No foreign key from `products` to the category translation table.** Two
   categories (`pc_gamer`, `portateis_cozinha_e_preparadores_de_alimentos`)
   have no translation. Queries use `LEFT JOIN`.
3. **`geolocation` is reduced to `zip_code_location`.** The raw file has about
   1,000,163 rows for 19,015 distinct prefixes, so the prefix is not unique and
   a direct join would multiply rows. The ETL keeps one row per prefix (mean
   latitude/longitude). City and state are dropped because the same city appears
   with different spellings (for example "sao paulo" and "são paulo"); city and
   state are read from `customers` and `sellers` instead. No foreign key from
   customers/sellers to it: 157 customer and 7 seller prefixes are missing.
4. **`customer_id` is per order; `customer_unique_id` is the person.** Counting
   customers by `customer_id` gives 99,441; by `customer_unique_id` it is
   96,096. Repeat-buyer analysis must use `customer_unique_id`.
5. **Source anomalies are kept, not "fixed", and documented.** Examples: 8
   delivered orders without a delivery date, 6 canceled orders with one, 4
   products with weight 0, 2 credit-card payments with 0 installments. This is
   why there is no `CHECK` on installments or weight.
6. **Money is `NUMERIC(10,2)`, not float.**
7. **`order_status`, `payment_type` and `review_score` have `CHECK`
   constraints** matching the values observed in the data.

## Data quality tests

`tests/test_data_quality.py` has 24 tests: row counts for all tables, 5-digit
zip codes, preserved leading zeros, the documented anomalies, no orphan rows,
renamed columns. Run: `python -m pytest tests -v`

Note: the expected numbers in these tests are calibrated to this exact version of the Olist dataset (the 9 files as downloaded). A different release of the data can fail them on purpose.

Further test files cover the MongoDB part and the hardening of the migration: `tests/test_mongo_transform.py` (11 unit tests, no database), `tests/test_mongo_migration.py` (16 tests; 15 of them compare MongoDB with PostgreSQL, including a field-by-field comparison of 1,000 sampled orders against raw SQL, and run only when `MONGO_HOST` is set), and small tests for the command-line arguments, required environment variables, bulk-write error logging, indexes, the schema validator and the read snapshot. The Docker pipeline runs the PostgreSQL checks before migration and the rest of the suite afterwards. The [MongoDB validator](docs/mongodb/schema_design.md#validation) checks new writes. A post-migration test also checks stored orders against the current schema. Tests requiring MongoDB are skipped when `MONGO_HOST` is unset.
[GitHub Actions](docs/platform/ci.md) runs lint and unit tests before seven
integration jobs. The Compose job uses one synthetic order. The full release
and CSV load are checked separately on docker-lab.

## Sample results (`sql/02_analysis.sql`)

Monthly and category revenue both sum item prices on delivered orders only, excluding freight. The quality suite checks the totals across all categories before applying the top-ten limit.

- **Repeat-buyer rate: 3.12%** (2,997 of 96,096 people), computed with
  `customer_unique_id`. Counting by `customer_id` would wrongly give 0%.
- **Monthly revenue** (delivered orders) grows from about 112k in Jan 2017 to
  roughly 840k to 980k per month in 2018, with a peak in Nov 2017 (7,289
  orders). 2016 has almost no data.
- **Delivery time** is lowest in SP (8.8 days, 40,494 orders) and highest in
  northern states such as RR (29.4 days) and AP (27.2 days), which have few
  orders.
- **Top categories by revenue:** health_beauty, watches_gifts, bed_bath_table.
- **547 orders have more than one review**, so naive joins to reviews would
  duplicate rows.

## Run the core services with Docker

Requires Docker with the Compose plugin. Raw data files must be in `data/raw/olist/`.

1. Create a `.env` file next to `docker-compose.yml`:

````text
DB_NAME=olist
DB_USER=olist_user
DB_PASSWORD=choose_a_password
MONGO_DB=olist
MONGO_USER=olist_mongo
MONGO_PASSWORD=choose_a_password
````

2. Run the whole pipeline with one command (starts PostgreSQL and MongoDB, checks or creates the schema, loads and validates PostgreSQL data, migrates orders to MongoDB, creates the two measured MongoDB indexes, then runs the remaining tests and analytical queries):

````text
docker compose up --build --abort-on-container-exit
````

3. On a rerun the schema step compares existing columns, nullability, primary keys, foreign keys and check constraints with a temporary copy of the DDL. This requires the PostgreSQL TEMP privilege. Missing tables in a partial schema or incompatible definitions stop the pipeline. Empty tables can be loaded after an interrupted first run.
4. For this fixed CSV release, the loader skips a populated database only when all nine counts match `src/olist_pipeline/dataset.py`. A partial load stops the run. Matching counts alone do not validate the contents. PostgreSQL quality tests must also pass before the migration can start.
5. Only for an intentional replacement in the lab, use `python src/olist_pipeline/load_data.py --reload` inside the app container. It truncates only the nine named tables with `RESTRICT`, which refuses external foreign-key dependencies. A count mismatch rolls the transaction back. Later quality-test failures block migration but do not undo that commit.

The MongoDB migration is idempotent too: running it again replaces each document with an identical one.

### Lab operations

The app runs as UID 10001 with a read-only filesystem, a temporary /tmp and a read-only data mount. Give that UID read access to CSV files and traversal access to their directories on Linux. Keep private files outside the data directory. The build context excludes local data, credentials and logs.

Compose rejects missing or empty database settings. The database checks authenticate against the database containers before starting the app. If credentials change, existing volumes retain their original accounts.

Before shutting down the VM, let the pipeline finish, run `docker compose stop` and verify the container states with `docker compose ps -a`. PostgreSQL and MongoDB have a 60-second grace period. Then shut down Ubuntu and wait for the VM to power off before stopping Windows.

**Destructive lab reset only.** The following command deletes named volumes for this project, including PostgreSQL, MongoDB and potentially the Spark lake. Do not use it for routine shutdown.

````text
docker compose down -v
````

## Project structure

````text
data/raw/olist/            raw files (git-ignored)
docs/                      data_source.md (profiling), erd_design.md (decisions)
docs/mongodb/              use_case, schema_design, migration_design,
                           index_results, sql_vs_mongodb
sql/                       00_drop.sql, 01_create_tables.sql, 02_analysis.sql
src/olist_pipeline/        apply_schema.py, load_data.py, run_queries.py,
                           profile_table.py, config.py, mongo_transform.py,
                           mongo_schema.py, migrate_to_mongo.py,
                           ensure_indexes.py, mongo_explain.py,
                           mongo_aggregations.py, compare_sql_mongo.py,
                           pg_nested.py
tests/                     test_data_quality.py, test_mongo_transform.py,
                           test_mongo_migration.py, test_migrate_cli.py,
                           test_migrate_env.py, test_migrate_write.py,
                           test_migrate_snapshot.py, test_config.py,
                           test_ensure_indexes.py, test_mongo_schema.py
.github/workflows/         ci.yml (GitHub Actions: lint, unit tests and seven smoke jobs)
ruff.toml, requirements-dev.txt   lint configuration and the pinned linter
docs/platform/             architecture, runbooks, benchmarks and limitations
spark_jobs/                Bronze, Silver, staging, streaming and Delta experiments
dbt/                       staging views, facts, dimensions, snapshot and tests
docker/                    Spark, Airflow, Kafka and Delta lab environments
````

## Limitations and next steps

- The 2016 to 2018 release is static. Count checks alone cannot detect all changes to values.
- Full MongoDB upserts do not remove stale documents. The separate [outbox lab](docs/platform/order-sync.md) handles order refreshes and deletions. Shared dimension changes still require reconciliation.
- A migration checkpoint can resume a stable release. It does not preserve a database snapshot across process restarts.
- The single-broker Kafka lab has no replica failover. Replayed lifecycle events use historical timestamps. Late events can leave the hourly report incomplete.
- The VM tests use local Parquet storage and local Spark. Cluster throughput, object storage and production failover remain unmeasured.
- The MongoDB read comparison found no consistent speed advantage. Index maintenance cost during writes remains unmeasured.
