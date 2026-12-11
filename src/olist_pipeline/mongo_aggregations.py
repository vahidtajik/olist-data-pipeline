"""Check two aggregations against PostgreSQL, then measure them in MongoDB.

Usage (inside Docker): python src/olist_pipeline/mongo_aggregations.py
Exit code 1 if MongoDB and PostgreSQL disagree.
"""
import os
import statistics
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from pymongo import MongoClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from olist_pipeline.config import DB_VARS, MONGO_VARS, require_env

load_dotenv(override=True)
RUNS = 5

REVENUE_SQL = """
SELECT date_trunc('month', o.order_purchase_timestamp)::date AS month,
       count(DISTINCT o.order_id) AS orders,
       sum(i.price) AS revenue
FROM orders o
JOIN order_items i ON i.order_id = o.order_id
WHERE o.order_status = 'delivered'
GROUP BY 1
ORDER BY 1
"""
REVENUE_PIPELINE = [
    {"$match": {"order_status": "delivered", "items.0": {"$exists": True}}},
    {"$project": {
        "month": {"$dateTrunc": {"date": "$order_purchase_timestamp", "unit": "month"}},
        "revenue": {"$sum": "$items.price"},
    }},
    {"$group": {"_id": "$month", "orders": {"$sum": 1}, "revenue": {"$sum": "$revenue"}}},
    {"$sort": {"_id": 1}},
]

PAYMENT_SQL = """
SELECT payment_type, count(*) AS payments, sum(payment_value) AS value
FROM order_payments
GROUP BY 1
ORDER BY 1
"""
PAYMENT_PIPELINE = [
    {"$unwind": "$payments"},
    {"$group": {"_id": "$payments.payment_type",
                "payments": {"$sum": 1},
                "value": {"$sum": "$payments.payment_value"}}},
    {"$sort": {"_id": 1}},
]

CASES = [
    ("monthly revenue", REVENUE_SQL, REVENUE_PIPELINE, True),
    ("payments by type", PAYMENT_SQL, PAYMENT_PIPELINE, False),
]


def pg_connection():
    require_env(*DB_VARS)
    url = URL.create(
        drivername="postgresql+psycopg",
        username=os.getenv("DB_USER"), password=os.getenv("DB_PASSWORD"),
        host=os.getenv("DB_HOST"), port=int(os.getenv("DB_PORT")),
        database=os.getenv("DB_NAME"),
    )
    return create_engine(url).connect()


def pg_result(conn, sql):
    return {r[0]: tuple(r[1:]) for r in conn.execute(text(sql))}


def mongo_result(coll, pipeline, key_is_date):
    out = {}
    for d in coll.aggregate(pipeline):
        key = d["_id"].date() if key_is_date else d["_id"]
        out[key] = tuple(v.to_decimal() if hasattr(v, "to_decimal") else v
                         for name, v in d.items() if name != "_id")
    return out


def examined(db, pipeline):
    r = db.command({"explain": {"aggregate": "orders", "pipeline": pipeline, "cursor": {}},
                    "verbosity": "executionStats"})
    try:
        es = r.get("executionStats") or r["stages"][0]["$cursor"]["executionStats"]
        return es["totalDocsExamined"], es["totalKeysExamined"]
    except (KeyError, IndexError):
        return None, None  # explain layout differs: report n/a instead of guessing


def main() -> int:
    require_env(*MONGO_VARS)
    client = MongoClient(
        host=os.getenv("MONGO_HOST"), port=int(os.getenv("MONGO_PORT")),
        username=os.getenv("MONGO_USER"), password=os.getenv("MONGO_PASSWORD"),
        authSource="admin", serverSelectionTimeoutMS=5000,
    )
    db = client[os.getenv("MONGO_DB")]
    coll = db["orders"]
    print("indexes present:", sorted(coll.index_information().keys()))

    bad = 0
    with pg_connection() as conn:
        for name, sql, pipeline, key_is_date in CASES:
            pg = pg_result(conn, sql)
            mg = mongo_result(coll, pipeline, key_is_date)
            same = pg == mg
            bad += 0 if same else 1
            print(f"\n== {name}: {'MATCH' if same else 'DIFF'} ({len(pg)} groups in PostgreSQL, {len(mg)} in MongoDB)")
            if not same:
                for k in sorted(set(pg) | set(mg), key=str)[:5]:
                    if pg.get(k) != mg.get(k):
                        print("  ", k, "pg:", pg.get(k), "mongo:", mg.get(k))
            docs, keys = examined(db, pipeline)
            times = []
            for _ in range(RUNS):
                t0 = time.perf_counter()
                list(coll.aggregate(pipeline))
                times.append((time.perf_counter() - t0) * 1000)
            print(f"   docsExamined={docs} keysExamined={keys} "
                  f"median_ms={statistics.median(times):.0f} (client wall time, {RUNS} runs)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())