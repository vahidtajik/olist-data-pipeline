"""Migrate orders from PostgreSQL (source of truth) to MongoDB (derived read model).

Usage:
    python src/olist_pipeline/migrate_to_mongo.py [--batch-size N] [--limit N] [--drop] [--checkpoint NAME [--resume]]

Safe to re-run: every order is written with an upsert keyed by _id = order_id.
Only --drop deletes the collection. It checks the first batch before dropping,
but a later failure can leave a partial collection.
"""
import argparse
import logging
import os
import sys
import time
from collections import defaultdict
from contextlib import ExitStack
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # so "olist_pipeline" imports work as a script

from dotenv import load_dotenv
from pymongo import MongoClient, ReplaceOne
from pymongo.errors import BulkWriteError, PyMongoError
from pymongo.write_concern import WriteConcern
from sqlalchemy import bindparam, text
from sqlalchemy.exc import SQLAlchemyError

from olist_pipeline.config import MONGO_VARS, pg_engine, require_env
from olist_pipeline.mongo_schema import apply_validator
from olist_pipeline.mongo_transform import build_order_document

load_dotenv(override=True)
log = logging.getLogger("migrate")

SQL_ORDERS = text("SELECT * FROM orders WHERE order_id > :last ORDER BY order_id LIMIT :n")
SQL_CUSTOMERS = text("SELECT * FROM customers WHERE customer_id IN :ids").bindparams(
    bindparam("ids", expanding=True))
SQL_ITEMS = text("""
    SELECT oi.*, p.product_category_name, t.product_category_name_english,
           s.seller_city, s.seller_state
    FROM order_items oi
    LEFT JOIN products p ON p.product_id = oi.product_id
    LEFT JOIN product_category_name_translation t ON t.product_category_name = p.product_category_name
    LEFT JOIN sellers s ON s.seller_id = oi.seller_id
    WHERE oi.order_id IN :ids
""").bindparams(bindparam("ids", expanding=True))
SQL_PAYMENTS = text("SELECT * FROM order_payments WHERE order_id IN :ids").bindparams(
    bindparam("ids", expanding=True))
SQL_REVIEWS = text("SELECT * FROM order_reviews WHERE order_id IN :ids").bindparams(
    bindparam("ids", expanding=True))


def snapshot_connection(engine):
    """One consistent snapshot for the whole extract (REPEATABLE READ, set before the first query)."""
    return engine.connect().execution_options(isolation_level="REPEATABLE READ")


def mongo_collection():
    require_env(*MONGO_VARS)
    client = MongoClient(
        host=os.getenv("MONGO_HOST"),
        port=int(os.getenv("MONGO_PORT")),
        username=os.getenv("MONGO_USER"),
        password=os.getenv("MONGO_PASSWORD"),
        authSource="admin",
        serverSelectionTimeoutMS=5000,
    )
    return client, client[os.getenv("MONGO_DB")]["orders"]


def rows(conn, stmt, **params):
    return [dict(r._mapping) for r in conn.execute(stmt, params)]


def group_by_order(rows_):
    out = defaultdict(list)
    for r in rows_:
        out[r["order_id"]].append(r)
    return out


def fetch_batch(conn, last, n):
    """Five queries per batch, no matter how many orders (no N+1)."""
    orders = rows(conn, SQL_ORDERS, last=last, n=n)
    return related(conn, orders)


def related(conn, orders):
    if not orders:
        return [], {}, {}, {}, {}
    ids = [o["order_id"] for o in orders]
    customer_ids = list({o["customer_id"] for o in orders})
    customers = {c["customer_id"]: c for c in rows(conn, SQL_CUSTOMERS, ids=customer_ids)}
    items = group_by_order(rows(conn, SQL_ITEMS, ids=ids))
    payments = group_by_order(rows(conn, SQL_PAYMENTS, ids=ids))
    reviews = group_by_order(rows(conn, SQL_REVIEWS, ids=ids))
    return orders, customers, items, payments, reviews


def fetch_document(conn, oid):
    """Rebuild exactly one order from the same joins as the bulk path."""
    selected = rows(conn, text("SELECT * FROM orders WHERE order_id = :oid"), oid=oid)
    orders, customers, items, payments, reviews = related(conn, selected)
    if not orders:
        return None
    order = orders[0]
    return build_order_document(order, customers[order["customer_id"]], items.get(oid, []),
                                payments.get(oid, []), reviews.get(oid, []))


def write(coll, ops, oids):
    """Count individual failures, but stop if batch acknowledgement is uncertain."""
    try:
        r = coll.bulk_write(ops, ordered=False)
        return r.upserted_count, r.modified_count, 0
    except BulkWriteError as e:
        d = e.details or {}
        errors = d.get("writeErrors", [])
        for err in errors:
            idx = err.get("index")
            oid = oids[idx] if isinstance(idx, int) and 0 <= idx < len(oids) else None
            log.error("bulk write failed: op_index=%s order_id=%s code=%s",
                      idx, oid, err.get("code"))
        # A concern error applies to the batch. Some writes may already exist.
        # Never infer a failed document count or print the original operations.
        concerns = d.get("writeConcernErrors") or []
        if concerns or not errors:
            codes = [err.get("code") for err in concerns]
            raise SystemExit(
                f"STOP: MongoDB bulk write outcome uncertain (write concern codes: {codes}). "
                "Check the database before rerunning the migration."
            ) from None
        return d.get("nUpserted", 0), d.get("nModified", 0), len(errors)


def main() -> int:
    ap = argparse.ArgumentParser(allow_abbrev=False)
    ap.add_argument("--batch-size", type=int, default=500)
    ap.add_argument("--limit", type=int, default=None, help="only migrate the first N orders (for testing)")
    ap.add_argument("--drop", action="store_true", help="drop the MongoDB collection first")
    ap.add_argument("--checkpoint", help="new migration name, or an existing name with --resume")
    ap.add_argument("--resume", action="store_true", help="continue after the last acknowledged batch")
    args = ap.parse_args()
    if args.resume and not args.checkpoint:
        ap.error("--resume requires --checkpoint NAME")
    if args.checkpoint is not None and (not args.checkpoint.strip() or args.drop or args.limit is not None):
        ap.error("checkpoints require a name and cannot be combined with --drop or --limit")
    if args.batch_size < 1:
        ap.error("--batch-size must be >= 1")
    if args.limit is not None and args.limit < 1:
        ap.error("--limit must be >= 1")
    if args.drop and args.limit is not None:
        ap.error("--drop cannot be combined with --limit (it would leave a partial collection)")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    try:
        with ExitStack() as stack:
            engine = pg_engine()
            stack.callback(engine.dispose)
            client, coll = mongo_collection()
            stack.callback(client.close)
            client.admin.command("ping")
            return migrate(engine, coll, args)
    except (PyMongoError, SQLAlchemyError) as exc:
        # Driver messages may contain query parameters or document contents.
        log.error("Migration stopped (%s). Check both databases before retrying.", type(exc).__name__)
        return 1


def open_checkpoint(conn, coll, name, resume):
    db = coll.database
    info = next(db.list_collections(filter={"name": coll.name}))
    identity = {"_id": name, "target": info["info"]["uuid"],
                "source": conn.execute(text(
                    "SELECT current_database() || ':' || 'public.orders'::regclass::oid::text"
                )).scalar_one(), "complete": False}
    checkpoints = db.get_collection("migration_checkpoints", write_concern=WriteConcern(w=1, j=True))
    if resume:
        state = checkpoints.find_one(identity)
        if not state:
            raise SystemExit("No unfinished checkpoint for this source and target")
        last = state["last"]
    else:
        checkpoints.insert_one(dict(identity, last=""))
        last = ""
    return checkpoints, identity, last


def advance(checkpoints, identity, previous, current, complete=False):
    result = checkpoints.update_one(dict(identity, last=previous),
                                    {"$set": {"last": current, "complete": complete}})
    if result.matched_count != 1:
        raise SystemExit("Checkpoint changed concurrently. Stop and inspect the migration.")


def migrate(engine, coll, args):
    if not args.drop:
        apply_validator(coll.database, coll.name)

    total = {"extracted": 0, "transformed": 0, "inserted": 0, "modified": 0, "failed": 0}
    last, batch_no, t0 = "", 0, time.perf_counter()

    with snapshot_connection(engine) as conn:
        if args.checkpoint:
            coll = coll.with_options(write_concern=WriteConcern(w=1, j=True))
            checkpoints, identity, last = open_checkpoint(conn, coll, args.checkpoint, args.resume)
            log.info("Checkpoint starts after order_id=%s", last)
        while True:
            n = args.batch_size
            if args.limit is not None:
                n = min(n, args.limit - total["extracted"])
                if n <= 0:
                    break
            tb = time.perf_counter()
            orders, customers, items, payments, reviews = fetch_batch(conn, last, n)
            if not orders:
                if args.drop and batch_no == 0:
                    log.error("Refusing --drop: source returned no orders.")
                    return 1
                break
            batch_no += 1
            previous, last = last, orders[-1]["order_id"]
            total["extracted"] += len(orders)

            transform_failed = 0
            ops = []
            oids = []
            for o in orders:
                oid = o["order_id"]
                try:
                    doc = build_order_document(o, customers[o["customer_id"]], items.get(oid, []),
                                               payments.get(oid, []), reviews.get(oid, []))
                    ops.append(ReplaceOne({"_id": oid}, doc, upsert=True))
                    oids.append(oid)
                except Exception as e:  # noqa: BLE001 - counted as failed and logged, run continues
                    transform_failed += 1
                    log.error("transform failed for order %s: %s", oid, type(e).__name__)
            total["transformed"] += len(ops)

            # Validate the first batch before an explicit destructive reset.
            # This is not an atomic replacement: later batches can still fail.
            if args.drop and batch_no == 1:
                if transform_failed:
                    log.error("Refusing --drop: first batch has invalid orders.")
                    return 1
                log.warning("--drop: dropping MongoDB collection %s", coll.full_name)
                coll.drop()
                apply_validator(coll.database, coll.name)

            inserted = modified = failed = 0
            if ops:
                inserted, modified, failed = write(coll, ops, oids)
            failed += transform_failed
            total["inserted"] += inserted
            total["modified"] += modified
            total["failed"] += failed
            log.info("batch %d: orders=%d inserted=%d modified=%d failed=%d in %.2fs",
                     batch_no, len(orders), inserted, modified, failed, time.perf_counter() - tb)

            if args.checkpoint:
                if failed:
                    log.error("Batch failed. Resume from the previous checkpoint after correcting the cause.")
                    break
                advance(checkpoints, identity, previous, last)
        if args.checkpoint and not total["failed"]:
            advance(checkpoints, identity, last, last, complete=True)

    secs = time.perf_counter() - t0
    log.info("documents in MongoDB collection %s: %d", coll.full_name, coll.count_documents({}))
    status = "FAILED" if total["failed"] else "DONE"
    log.info("%s %s in %.1fs (%.0f orders/s)", status, total, secs, total["extracted"] / secs if secs else 0)
    return 1 if total["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())