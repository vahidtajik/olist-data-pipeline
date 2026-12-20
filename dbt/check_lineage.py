"""Check direct dbt dependencies for the four fact grains after docs generate."""

import json
from pathlib import Path

FACTS = {
    "orders": "fact_orders",
    "order_items": "fact_order_items",
    "order_payments": "fact_payments",
    "order_reviews": "fact_reviews",
}


def check(parents):
    for table, fact in FACTS.items():
        source = f"source.olist.silver.{table}"
        stage = f"model.olist.stg_{table}"
        model = f"model.olist.{fact}"
        for parent, child in [(source, stage), (stage, model)]:
            if parent not in parents.get(child, []):
                raise ValueError(f"Missing dbt dependency {parent} -> {child}")
        print(f"VERIFIED {source} -> {stage} -> {model}")


if __name__ == "__main__":
    check(json.loads(Path("target/manifest.json").read_text())["parent_map"])
