"""Create the MongoDB indexes that earned their place by measurement (idempotent).

Usage (inside Docker): python src/olist_pipeline/ensure_indexes.py [--names NAME ...]

idx_order_status is deliberately not offered here: it made 'delivered' queries
and monthly revenue slower (see docs/mongodb/index_results.md).
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from olist_pipeline.migrate_to_mongo import mongo_collection

CANDIDATES = {
    "idx_customer_unique_id": "customer.customer_unique_id",
    "idx_items_category": "items.product_category",
}
# Only indexes whose benefit was measured (docs/mongodb/index_results.md).
PERMANENT = ["idx_customer_unique_id", "idx_items_category"]


def ensure_indexes(coll, names):
    """Create the named indexes. Creating one that already exists is a no-op."""
    for name in names:
        coll.create_index(CANDIDATES[name], name=name)
    return sorted(coll.index_information())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--names", nargs="+", choices=sorted(CANDIDATES), default=PERMANENT)
    args = ap.parse_args()
    client, coll = mongo_collection()
    try:
        print("indexes now:", ensure_indexes(coll, args.names))
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())