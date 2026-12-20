"""Record host-dispatched operations in the isolated Olist fixture."""

import json
from contextlib import contextmanager
from time import monotonic_ns

RAW = ("orders", "customers", "sellers", "products", "order_payments", "order_reviews",
       "order_items", "zip_code_location", "product_category_name_translation")
MARTS = ("dim_date", "dim_customer", "dim_seller", "dim_product",
         "fact_orders", "fact_order_items", "fact_reviews", "fact_payments")
TABLE = "olist_ops.pipeline_task_metrics"


def total(sql, schema, names):
    parts = [f"(SELECT count(*) FROM {schema}.{name})" for name in names]
    return int(sql("SELECT " + " + ".join(parts) + ";"))


def dbt_counts(sql, step):
    if step == "dbt_run":
        return total(sql, "olist_raw", RAW), total(sql, "olist_staging_marts", MARTS)
    if step == "snapshot":
        return (int(sql("SELECT count(*) FROM olist_staging.stg_products;")),
                int(sql("SELECT count(*) FROM olist_staging_history.product_history;")))
    # Tests are assertions, not a transformation between row sets.
    return None, None


def spark_counts(stdout):
    summaries = [line.split() for line in stdout.splitlines() if line.startswith("OLIST_ROWS ")]
    if len(summaries) != 1 or len(summaries[0]) != 3:
        raise ValueError("Missing or ambiguous Spark row summary")
    _, incoming, outgoing = summaries[0]
    return int(incoming), int(outgoing)


@contextmanager
def measure(sql, run_id, step, attempt, month):
    # The caller supplies a UUID run ID and a fixed step name. Bind through psql.
    sql(f"""INSERT INTO {TABLE} (run_id, task_id, attempt, purchase_month)
            VALUES (:'run', :'step', :attempt, (:'month' || '-01')::date);""",
        month, run=run_id, step=step, attempt=attempt)
    start = monotonic_ns()
    counts = [None, None]
    status = "failed"
    try:
        yield counts
        status = "success"
    finally:
        elapsed = (monotonic_ns() - start) // 1_000_000
        incoming, outgoing = counts if status == "success" else (None, None)
        sql(f"""UPDATE {TABLE} SET status=:'status', duration_ms=:duration,
                rows_in=NULLIF(:'incoming', '')::bigint, rows_out=NULLIF(:'outgoing', '')::bigint
                WHERE run_id=:'run' AND task_id=:'step' AND attempt=:attempt;""",
            month, run=run_id, step=step, attempt=attempt, status=status, duration=elapsed,
            incoming="" if incoming is None else incoming, outgoing="" if outgoing is None else outgoing)
        print(json.dumps({
            "event": "task_finished", "run_id": run_id, "task_id": step,
            "attempt": attempt, "purchase_month": month, "status": status,
            "duration_ms": elapsed, "rows_in": incoming, "rows_out": outgoing,
        }), flush=True)
