"""Pure-Python helpers shared by the Spark jobs and the tests (no pyspark import here)."""

from decimal import Decimal

TS_FORMAT = "yyyy-MM-dd HH:mm:ss"  # Spark date_format pattern
PG_TS_FORMAT = "YYYY-MM-DD HH24:MI:SS"  # PostgreSQL to_char pattern, same text

# What to reconcile after copying each table to the lake: sums of numeric columns
# and min/max of timestamp columns (compared as text, so no time-zone conversion is hidden).
TABLES = {
    "customers": {"sums": [], "times": []},
    "sellers": {"sums": [], "times": []},
    "products": {"sums": [], "times": []},
    "product_category_name_translation": {"sums": [], "times": []},
    "zip_code_location": {"sums": [], "times": []},
    "orders": {
        "sums": [],
        "times": [
            "order_purchase_timestamp",
            "order_approved_at",
            "order_delivered_carrier_date",
            "order_delivered_customer_date",
            "order_estimated_delivery_date",
        ],
    },
    "order_items": {"sums": ["price", "freight_value"], "times": ["shipping_limit_date"]},
    "order_payments": {"sums": ["payment_value"], "times": []},
    "order_reviews": {
        "sums": ["review_score"],
        "times": ["review_creation_date", "review_answer_timestamp"],
    },
}

# Only orders is partitioned: by purchase month (derived column), see ADR-007.
PARTITIONS = {
    "orders": {"column": "purchase_month", "source": "order_purchase_timestamp", "format": "yyyy-MM"},
}


def pg_stats_sql(table, spec):
    parts = ["count(*)::text AS n"]
    for col in spec["sums"]:
        parts.append(f"sum({col})::text AS sum_{col}")
    for col in spec["times"]:
        parts.append(f"to_char(min({col}), '{PG_TS_FORMAT}') AS min_{col}")
        parts.append(f"to_char(max({col}), '{PG_TS_FORMAT}') AS max_{col}")
    return f"SELECT {', '.join(parts)} FROM {table}"


def _normalize(key, value):
    if value is None:
        return None
    if key == "n" or key.startswith("sum_"):
        return Decimal(str(value))
    return str(value)


def compare_stats(pg, lake):
    """Return a list of differences; an empty list means both sides agree."""
    problems = []
    for key in sorted(set(pg) | set(lake)):
        if key not in pg or key not in lake:
            problems.append(f"{key}: missing on one side")
            continue
        if _normalize(key, pg[key]) != _normalize(key, lake[key]):
            problems.append(f"{key}: PostgreSQL {pg[key]!r} vs lake {lake[key]!r}")
    return problems