# TASK-309 | Olist marts

Run after [staging](staging.md) with the same PostgreSQL database and no concurrent
Silver refresh. The [model diagram](warehouse.md) defines the grain and relationships.
dbt combines the lab target schema and the custom schema, producing
`olist_staging_marts`. This keeps the eight tables separate from the nine
`olist_staging` views. Each build replaces tables individually. Only consume
results after a successful build.

## Build and inspect

From the repository root, for the complete Olist release:

```bash
docker compose --profile dbt build dbt
docker compose --profile dbt run --rm --no-deps dbt build --vars '{"full_release": true}'
docker compose --profile dbt run --rm --no-deps dbt docs generate
```

The disposable docs container discards its files on exit. To keep the generated
site locally, bind a writable directory to `/project/target` when running
`docs generate`. Keep artifacts private because they include SQL and metadata.

## Correctness checks

- Key and relationship tests cover the [13 diagram edges](warehouse-erd.png).
  Left joins preserve unmatched rows so missing keys fail tests visibly.
- `mart_grains` compares business keys in both directions with EXCEPT ALL.
  It catches missing and repeated rows, including composite keys. Staging already
  checks uniqueness. The date dimension must be continuous.
- `mart_reconciliation` compares staging and mart metrics on any fixture.
  `olist_release` adds the Phase 1 reference totals only for the full release.
  Leave the variable unset for the synthetic CI fixture.
- Customer identity uses customer_unique_id across all order statuses.
  Revenue sums prices on delivered items, excluding freight. Payment totals
  cover every payment. Never join items directly to payments for either measure.

The first build uses full-refresh Type 1 dimensions. Historical change tracking
and incremental updates are separate work in TASK-310.

## Full release verification on docker-lab

On 2026-12-16 the runner mounted the models from `c621a5f` and the verified
Silver volume read-only. It loaded 569,774 Silver rows into an isolated lab
database. dbt built nine staging views and eight tables. All 88 data tests
passed, including the full-release test. The 105 successful build results
include models and tests. The [CI fixture](https://github.com/vahidtajik/olist-data-pipeline/actions/runs/49841952315)
ran 87 tests because it omits the release-specific check.

| Dimension | Rows | Fact | Rows |
|---|---:|---|---:|
| dim_customer | 99,441 | fact_orders | 99,441 |
| dim_product | 32,951 | fact_order_items | 112,650 |
| dim_seller | 3,095 | fact_payments | 103,886 |
| dim_date | 1,314 | fact_reviews | 99,224 |

The date spine covers 2016-09-04 through 2020-04-09. Four shipping deadlines
extend beyond 2018. The customer dimension counts purchase address records.
Grouping orders by customer_unique_id gave 96,096 people and 2,997 repeat
buyers (3.12%).

Independent SQL checks returned 96,478 delivered orders with 110,197 items
and BRL 13,221,498.11 in item revenue excluding freight. All payments totaled
BRL 16,008,872.12. There were 547 orders with multiple reviews. These are
aggregate checks. Full grouped query parity remains part of TASK-310.

The runner verified nonempty index.html, catalog.json and manifest.json
after dbt docs generate. The generated files and database were temporary.
Cleanup completed with exit code zero. Long gaps between container operations
make this run unsuitable for performance comparisons.
