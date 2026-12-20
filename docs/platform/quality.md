# TASK-320 - Data quality and observability

## Investigate a batch

Search the batch runner output for `"event": "task_finished"`. Each completed
attempt emits one JSON line after the metrics update. Group by run_id and
task_id, then order by attempt. A failed attempt has null row counts even
when some rows were processed. A successful dbt test also has null counts
because it checks assertions. Use status to tell them apart. A missing event
can indicate an interrupted runner or failed metrics write. Check the
[metrics table and CI export](metrics.md) for the same identifiers.

## Locate a discrepancy

Run `dbt test --select item_values_match` in the configured dbt container
after building the warehouse. If the test fails, run the compiled test query
in PostgreSQL to inspect order_id and order_item_id. Two prices can
change in opposite directions while revenue stays constant. The full join
checks missing and extra keys, price and freight at item grain. Existing
uniqueness checks catch repeated keys. This compares the mart with staging,
so it cannot detect an error already present in both layers.

## Follow a fact upstream

With the warehouse running, use the same dbt image and database as the build.
From the repository root, run the following in Bash.

```sh
docker compose --profile dbt run --rm --no-deps -T --entrypoint sh dbt -ec '
  dbt docs generate
  python check_lineage.py
'
```

The compose smoke job checks the generated manifest for eight direct edges
from Silver sources through staging to the order, item, payment and review
facts. For example, follow fact_order_items back to stg_order_items and
silver.order_items in the dbt docs graph. This validates declared dependencies
within dbt. Spark file provenance and column-level transformations are outside
that graph. The disposable CI container removes the generated docs on exit.
