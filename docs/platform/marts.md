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
