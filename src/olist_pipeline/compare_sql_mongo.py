"""Compare PostgreSQL and MongoDB on three read use cases (run inside Docker only).

Usage:
    python src/olist_pipeline/compare_sql_mongo.py                     # check results, then measure in the current index state
    python src/olist_pipeline/compare_sql_mongo.py --explain-pg  # read-only plans for 50 lookups per case
    python src/olist_pipeline/compare_sql_mongo.py --create-pg-indexes
    python src/olist_pipeline/compare_sql_mongo.py --drop-pg-indexes
Creating or dropping PostgreSQL indexes is refused unless DB_HOST is "db" (the throwaway Docker database).
"""
import argparse
import math
import os
import platform
import statistics
import sys
import time
from importlib.metadata import version
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv
from pymongo import MongoClient
from sqlalchemy import text

from olist_pipeline.config import MONGO_VARS, require_env
from olist_pipeline.mongo_aggregations import (
    REVENUE_PIPELINE,
    REVENUE_SQL,
    mongo_result,
    pg_connection,
    pg_result,
)
from olist_pipeline.pg_nested import pg_nested_order

load_dotenv(override=True)
N_SAMPLE = 200
REVENUE_RUNS = 5

PG_INDEXES = {
    "idx_pg_orders_customer_id": "CREATE INDEX IF NOT EXISTS idx_pg_orders_customer_id ON orders (customer_id)",
    "idx_pg_reviews_order_id": "CREATE INDEX IF NOT EXISTS idx_pg_reviews_order_id ON order_reviews (order_id)",
}
SIZE_TABLES = ["orders", "order_items", "order_payments", "order_reviews",
               "customers", "products", "sellers"]

FULL_ORDER_SQL = text("""
SELECT o.order_id, o.order_status, o.order_purchase_timestamp, o.order_approved_at,
       o.order_delivered_carrier_date, o.order_delivered_customer_date, o.order_estimated_delivery_date,
       c.customer_id, c.customer_unique_id, c.customer_zip_code_prefix, c.customer_city, c.customer_state,
       i.order_item_id, i.product_id, i.seller_id, i.shipping_limit_date, i.price, i.freight_value,
       COALESCE(t.product_category_name_english, p.product_category_name, 'unknown') AS product_category,
       s.seller_city, s.seller_state,
       pay.payment_sequential, pay.payment_type, pay.payment_installments, pay.payment_value,
       r.review_id, r.review_score, r.review_comment_title, r.review_comment_message,
       r.review_creation_date, r.review_answer_timestamp
FROM orders o
JOIN customers c ON c.customer_id = o.customer_id
LEFT JOIN order_items i ON i.order_id = o.order_id
LEFT JOIN products p ON p.product_id = i.product_id
LEFT JOIN product_category_name_translation t ON t.product_category_name = p.product_category_name
LEFT JOIN sellers s ON s.seller_id = i.seller_id
LEFT JOIN order_payments pay ON pay.order_id = o.order_id
LEFT JOIN order_reviews r ON r.order_id = o.order_id
WHERE o.order_id = :oid
""")
CUSTOMER_ORDERS_SQL = text("""
SELECT o.order_id, o.order_status, o.order_purchase_timestamp
FROM orders o JOIN customers c ON c.customer_id = o.customer_id
WHERE c.customer_unique_id = :u
ORDER BY o.order_purchase_timestamp, o.order_id
""")
SAMPLE_ORDERS_SQL = text("SELECT order_id FROM orders ORDER BY md5(order_id) LIMIT :n")
SAMPLE_CUSTOMERS_SQL = text(
    "SELECT customer_unique_id FROM customers GROUP BY customer_unique_id "
    "ORDER BY md5(customer_unique_id) LIMIT :n")


def percentile(sorted_times, q):
    """Nearest-rank percentile. For 200 samples p95 is observation 190."""
    if not sorted_times or not 0 < q <= 1:
        raise ValueError("expected observations and a quantile in (0, 1]")
    return sorted_times[math.ceil(q * len(sorted_times)) - 1]


def measure(fn, args):
    """First pass warms caches (not timed), second pass is timed per call."""
    for a in args:
        fn(a)
    times = []
    for a in args:
        t0 = time.perf_counter()
        fn(a)
        times.append((time.perf_counter() - t0) * 1000)
    times.sort()
    return statistics.median(times), percentile(times, 0.95)


def row(scenario, engine, n, res):
    print(f"| {scenario} | {engine} | {n} | {res[0]:.2f} | {res[1]:.2f} |")


def manage_pg_indexes(conn, create):
    if os.getenv("DB_HOST") != "db":
        print("REFUSED: index changes only run against the Docker PostgreSQL (DB_HOST=db).")
        return 2
    for name, ddl in PG_INDEXES.items():
        conn.execute(text(ddl if create else f"DROP INDEX IF EXISTS {name}"))
        print(("created " if create else "dropped ") + name)
    for t in ("customers", "orders", "order_reviews"):
        conn.execute(text(f"ANALYZE {t}"))
    conn.commit()
    return 0


def print_environment(conn, db):
    print("## Environment")
    print("PostgreSQL:", conn.execute(text("SELECT version()")).scalar()[:60])
    print("MongoDB:", db.client.server_info()["version"])
    print("Python", platform.python_version(), "| pymongo", version("pymongo"), "| psycopg", version("psycopg"))
    mb = 1024 * 1024
    total = conn.execute(text(
        "SELECT sum(pg_total_relation_size(c.oid)) FROM pg_class c "
        "JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'public' AND c.relname = ANY(:t)"), {"t": SIZE_TABLES}).scalar()
    st = db.command("collStats", "orders")
    print(f"PostgreSQL size of {len(SIZE_TABLES)} tables incl. indexes: {total / mb:.1f} MB")
    print(f"MongoDB orders: dataSize {st['size'] / mb:.1f} MB, storageSize {st['storageSize'] / mb:.1f} MB, "
          f"indexes {st['totalIndexSize'] / mb:.1f} MB")
    pg_idx = [r[0] for r in conn.execute(text(
        "SELECT indexname FROM pg_indexes WHERE schemaname = 'public' AND tablename = ANY(:t) ORDER BY 1"),
        {"t": SIZE_TABLES})]
    print("PostgreSQL indexes:", pg_idx)
    print("MongoDB indexes:", sorted(db["orders"].index_information().keys()))


def explain_pg(conn, n=50):
    """Server execution time and shared blocks for the two lookup scenarios."""
    cases = [
        ("full order", FULL_ORDER_SQL, "oid", SAMPLE_ORDERS_SQL, "order_reviews"),
        ("customer", CUSTOMER_ORDERS_SQL, "u", SAMPLE_CUSTOMERS_SQL, "orders"),
    ]
    for label, stmt, param, sample, relation in cases:
        ids = conn.execute(sample, {"n": n}).scalars().all()
        if not ids:
            raise ValueError("No sample rows. Load Olist before measuring.")
        for key in ids:
            conn.execute(stmt, {param: key}).fetchall()  # warm up
        explain = text("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + stmt.text)
        runs = [conn.execute(explain, {param: key}).scalar_one()[0] for key in ids]
        ms = statistics.median(run["Execution Time"] for run in runs)
        blocks = statistics.median(
            run["Plan"]["Shared Hit Blocks"] + run["Plan"]["Shared Read Blocks"] for run in runs
        )
        scans = sorted({scan for run in runs for scan in relation_scans(run["Plan"], relation)})
        print(f"{label}: n={len(ids)} median_ms={ms:.4f} median_blocks={blocks} {relation}={scans}")


def relation_scans(plan, relation):
    if plan.get("Relation Name") == relation:
        yield plan["Node Type"] + " " + plan.get("Index Name", "")
    for child in plan.get("Plans", []):
        yield from relation_scans(child, relation)


def main() -> int:
    ap = argparse.ArgumentParser(allow_abbrev=False)
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--create-pg-indexes", action="store_true")
    group.add_argument("--drop-pg-indexes", action="store_true")
    group.add_argument("--explain-pg", action="store_true")
    args = ap.parse_args()

    if args.explain_pg or args.create_pg_indexes or args.drop_pg_indexes:
        with pg_connection() as conn:
            if args.explain_pg:
                conn.execute(text("SET TRANSACTION READ ONLY"))
                explain_pg(conn)
                return 0
            return manage_pg_indexes(conn, create=args.create_pg_indexes)

    require_env(*MONGO_VARS)
    client = MongoClient(
        host=os.getenv("MONGO_HOST"), port=int(os.getenv("MONGO_PORT")),
        username=os.getenv("MONGO_USER"), password=os.getenv("MONGO_PASSWORD"),
        authSource="admin", serverSelectionTimeoutMS=5000)
    db = client[os.getenv("MONGO_DB")]
    coll = db["orders"]

    with client, pg_connection() as conn:

        order_ids = [r[0] for r in conn.execute(SAMPLE_ORDERS_SQL, {"n": N_SAMPLE})]
        customer_ids = [r[0] for r in conn.execute(SAMPLE_CUSTOMERS_SQL, {"n": N_SAMPLE})]
        if not order_ids or not customer_ids:
            print("No sample rows. Load Olist before measuring.")
            return 1
        print_environment(conn, db)

        # correctness first: if the two engines disagree, timing means nothing
        bad = 0
        for oid in order_ids:
            rows = [dict(r._mapping) for r in conn.execute(FULL_ORDER_SQL, {"oid": oid})]
            doc = coll.find_one({"_id": oid})
            same = (doc is not None
                    and len({r["order_item_id"] for r in rows} - {None}) == len(doc["items"])
                    and len({r["payment_sequential"] for r in rows} - {None}) == len(doc["payments"])
                    and len({r["review_id"] for r in rows} - {None}) == len(doc["reviews"]))
            bad += 0 if same else 1
        print(f"\ncheck full order: {len(order_ids) - bad}/{len(order_ids)} orders match")
        same = sum(
            1 for oid in order_ids if pg_nested_order(conn, oid) == coll.find_one({"_id": oid})
        )
        print(f"check nested document: {same}/{len(order_ids)} orders identical")
        bad2 = 0
        for u in customer_ids:
            pg_ids = [r[0] for r in conn.execute(CUSTOMER_ORDERS_SQL, {"u": u})]
            mg_ids = [d["_id"] for d in coll.find({"customer.customer_unique_id": u}, {"_id": 1})
                      .sort([("order_purchase_timestamp", 1), ("_id", 1)])]
            bad2 += 0 if pg_ids == mg_ids else 1
        print(f"check customer orders: {len(customer_ids) - bad2}/{len(customer_ids)} customers match")
        rev_ok = pg_result(conn, REVENUE_SQL) == mongo_result(coll, REVENUE_PIPELINE, True)
        print("check monthly revenue:", "MATCH" if rev_ok else "DIFF")
        if bad or same != len(order_ids) or bad2 or not rev_ok:
            print("results differ between the engines: not measuring")
            return 1

        print("\n## Timings (client wall time per call, ms; first pass warm-up)")
        print("| scenario | engine | calls | median | p95 |")
        print("|---|---|---|---|---|")
        row("full order by id", "PostgreSQL (one JOIN query)", len(order_ids),
            measure(lambda oid: conn.execute(FULL_ORDER_SQL, {"oid": oid}).fetchall(), order_ids))
        row(
            "full order by id", "PostgreSQL (5 queries + Python build)", len(order_ids),
            measure(lambda oid: pg_nested_order(conn, oid), order_ids))
        row("full order by id", "MongoDB (find _id)", len(order_ids),
            measure(lambda oid: coll.find_one({"_id": oid}), order_ids))
        row("orders of one customer", "PostgreSQL", len(customer_ids),
            measure(lambda u: conn.execute(CUSTOMER_ORDERS_SQL, {"u": u}).fetchall(), customer_ids))
        row("orders of one customer", "MongoDB", len(customer_ids),
            measure(lambda u: list(coll.find(
                {"customer.customer_unique_id": u},
                {"order_status": 1, "order_purchase_timestamp": 1}
            ).sort([("order_purchase_timestamp", 1), ("_id", 1)])), customer_ids))
        runs = [None] * REVENUE_RUNS
        row("monthly revenue", "PostgreSQL", REVENUE_RUNS,
            measure(lambda _: conn.execute(text(REVENUE_SQL)).fetchall(), runs))
        row("monthly revenue", "MongoDB", REVENUE_RUNS,
            measure(lambda _: list(coll.aggregate(REVENUE_PIPELINE)), runs))
    return 0


if __name__ == "__main__":
    sys.exit(main())