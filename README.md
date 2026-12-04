# Olist E-Commerce Data Pipeline (PostgreSQL)

An end-to-end relational data engineering project: raw CSV files go in, a
validated PostgreSQL database comes out, with data-quality tests and analytical
SQL on top.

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

## Architecture

````text
data/raw/olist/*.csv.gz
        |
        v
src/olist_pipeline/load_data.py   (pandas: clean, cast, aggregate)
        |
        v
PostgreSQL 17   (schema in sql/01_create_tables.sql)
        |
        +--> tests/test_data_quality.py   (pytest)
        +--> sql/02_analysis.sql          (analytical queries)
````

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

`tests/test_data_quality.py` has 23 tests: row counts for all tables, 5-digit
zip codes, preserved leading zeros, the documented anomalies, no orphan rows,
renamed columns. Run: `python -m pytest tests -v`

Note: the expected numbers in these tests are calibrated to this exact version of the Olist dataset (the 9 files as downloaded). A different release of the data can fail them on purpose.

## Sample results (`sql/02_analysis.sql`)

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

## Run with Docker (recommended)

Requires Docker with the Compose plugin. Raw data files must be in `data/raw/olist/`.

1. Create a `.env` file next to `docker-compose.yml`:

```text
DB_NAME=olist
DB_USER=olist_user
DB_PASSWORD=choose_a_password
```

2. Run the whole pipeline with one command (starts PostgreSQL, creates the schema, loads the data, runs the tests and the analytical queries):

```text
docker compose up --build --abort-on-container-exit
```

3. Running it again is safe: the schema and load steps refuse to run when the tables already contain data, so nothing is deleted by accident. To reload on purpose, run `python src/olist_pipeline/load_data.py --reload` inside the app container.

4. To reset everything (deletes the Docker database volume):

```text
docker compose down -v
```

## Project structure

````text
data/raw/olist/            raw files (git-ignored)
docs/                      data_source.md (profiling), erd_design.md (decisions)
sql/                       00_drop.sql, 01_create_tables.sql, 02_analysis.sql
src/olist_pipeline/        apply_schema.py, load_data.py, run_queries.py,
                           profile_table.py
tests/                     test_data_quality.py
````

## Limitations and next steps

- The load script is not idempotent: run it only on empty tables.
- No orchestration yet (Airflow is planned).
- Dataset covers 2016 to 2018 and is not live.