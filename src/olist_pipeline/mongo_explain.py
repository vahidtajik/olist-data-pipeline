"""Measure MongoDB query plans with explain("executionStats").

Usage (inside Docker):
    python src/olist_pipeline/mongo_explain.py                   # measure with the indexes that exist now
    python src/olist_pipeline/mongo_explain.py --create-indexes  # create the 3 extra indexes, then measure
    python src/olist_pipeline/mongo_explain.py --drop-indexes    # remove the 3 extra indexes (only those)
"""
import argparse
import os
import statistics
import sys
from pathlib import Path

from dotenv import load_dotenv
from pymongo import MongoClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from olist_pipeline.config import MONGO_VARS, require_env

load_dotenv(override=True)

INDEXES = {
    "idx_customer_unique_id": "customer.customer_unique_id",
    "idx_order_status": "order_status",
    "idx_items_category": "items.product_category",
}

QUERIES = [
    ("by _id", {"_id": "0008288aa423d2a3f00fcb17cd7d8719"}),
    ("by customer_unique_id", {"customer.customer_unique_id": "9e4159995424971423b98c4a8bc11529"}),
    ("status = canceled", {"order_status": "canceled"}),
    ("status = delivered", {"order_status": "delivered"}),
    ("items.product_category = garden_tools", {"items.product_category": "garden_tools"}),
]
RUNS = 5


def stage_chain(plan):
    names = []
    while plan:
        names.append(plan.get("stage", "?"))
        plan = plan.get("inputStage")
    return ">".join(names)


def explain_find(db, flt):
    return db.command({"explain": {"find": "orders", "filter": flt},
                       "verbosity": "executionStats"})


def measure(db):
    coll = db["orders"]
    print("indexes present:", sorted(coll.index_information().keys()))
    print(f"documents: {coll.count_documents({})}, median of {RUNS} explain runs (server time only)")
    for name, flt in QUERIES:
        times, last = [], None
        for _ in range(RUNS):
            last = explain_find(db, flt)
            times.append(last["executionStats"]["executionTimeMillis"])
        es = last["executionStats"]
        wp = last["queryPlanner"]["winningPlan"]
        plan = stage_chain(wp.get("queryPlan", wp))
        print(f"{name:40} {plan:22} returned={es['nReturned']:<6} "
              f"docs={es['totalDocsExamined']:<6} keys={es['totalKeysExamined']:<6} "
              f"ms={statistics.median(times)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--create-indexes", action="store_true")
    ap.add_argument("--drop-indexes", action="store_true")
    args = ap.parse_args()

    require_env(*MONGO_VARS)
    client = MongoClient(
        host=os.getenv("MONGO_HOST"), port=int(os.getenv("MONGO_PORT")),
        username=os.getenv("MONGO_USER"), password=os.getenv("MONGO_PASSWORD"),
        authSource="admin", serverSelectionTimeoutMS=5000,
    )
    db = client[os.getenv("MONGO_DB")]
    coll = db["orders"]

    if args.drop_indexes:
        existing = coll.index_information()
        for name in INDEXES:
            if name in existing:
                coll.drop_index(name)
                print("dropped", name)
        return
    if args.create_indexes:
        for name, key in INDEXES.items():
            coll.create_index(key, name=name)
    measure(db)


if __name__ == "__main__":
    main()