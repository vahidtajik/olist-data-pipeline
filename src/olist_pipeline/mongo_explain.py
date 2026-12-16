"""Measure MongoDB query plans with explain("executionStats").

Usage (inside Docker):
    python src/olist_pipeline/mongo_explain.py                   # current plans
    python src/olist_pipeline/mongo_explain.py --compare-scan    # alternate with a natural scan
    python src/olist_pipeline/mongo_explain.py --create-indexes  # lab only: include status
    python src/olist_pipeline/mongo_explain.py --drop-indexes    # lab only: remove status only
"""
import argparse
import os
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from olist_pipeline.ensure_indexes import CANDIDATES, PERMANENT, ensure_indexes
from olist_pipeline.migrate_to_mongo import mongo_collection

TRIAL = "idx_order_status"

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


def explain_find(db, flt, scan=False):
    query = {"find": "orders", "filter": flt}
    if scan:
        query["hint"] = {"$natural": 1}
    return db.command({"explain": query, "verbosity": "executionStats"})


def samples(db, flt, compare_scan):
    # Alternate which plan runs first, excluding one warm-up pair.
    modes = ["auto", "scan"] if compare_scan else ["auto"]
    results = {mode: [] for mode in modes}
    counts = set()
    for i in range(RUNS + 1):
        for mode in (modes if i % 2 else reversed(modes)):
            result = explain_find(db, flt, scan=mode == "scan")
            stats = result["executionStats"]
            counts.add(stats["nReturned"])
            if i:
                plan = result["queryPlanner"]["winningPlan"]
                results[mode].append((stage_chain(plan.get("queryPlan", plan)), stats))
    if len(counts) != 1:
        raise ValueError("Result count changed during explain. Repeat on a stable snapshot.")
    return results


def measure(db, compare_scan=False):
    coll = db["orders"]
    print("indexes present:", sorted(coll.index_information()))
    print(f"documents: {coll.count_documents({})}, median of {RUNS} explain runs (server time only)")
    for name, flt in QUERIES:
        for mode, runs in samples(db, flt, compare_scan).items():
            plans = sorted({plan for plan, _ in runs})
            docs = statistics.median(s["totalDocsExamined"] for _, s in runs)
            keys = statistics.median(s["totalKeysExamined"] for _, s in runs)
            ms = statistics.median(s["executionTimeMillis"] for _, s in runs)
            returned = runs[0][1]["nReturned"]
            print(f"{name} {mode} {','.join(plans)} returned={returned} docs={docs} keys={keys} ms={ms}")


def drop_trial(coll):
    info = coll.index_information().get(TRIAL)
    if info is None:
        return
    custom_options = set(info) - {"v", "key", "ns", "name"}
    if TRIAL in CANDIDATES or custom_options or list(info["key"]) != [("order_status", 1)]:
        raise SystemExit("Refusing to drop an index with an unexpected definition.")
    coll.drop_index(TRIAL)
    print("dropped", TRIAL)


def main():
    ap = argparse.ArgumentParser(allow_abbrev=False)
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--create-indexes", action="store_true")
    group.add_argument("--drop-indexes", action="store_true", help="drop only the trial status index")
    ap.add_argument("--compare-scan", action="store_true")
    args = ap.parse_args()
    if (args.drop_indexes or args.create_indexes) and os.getenv("MONGO_HOST") != "mongo":
        ap.error("index changes require the Docker lab (MONGO_HOST=mongo)")
    client, coll = mongo_collection()
    with client:
        if args.drop_indexes:
            drop_trial(coll)
            return
        if args.create_indexes:
            ensure_indexes(coll, PERMANENT)
            coll.create_index("order_status", name=TRIAL)
        measure(coll.database, args.compare_scan)


if __name__ == "__main__":
    main()
