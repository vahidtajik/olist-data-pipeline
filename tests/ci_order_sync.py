"""Only for the disposable sync-smoke job. The host controls the MongoDB outage."""

import os
import sys
import time
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

from bson.decimal128 import Decimal128
from sqlalchemy import text

from olist_pipeline import migrate_to_mongo as bulk
from olist_pipeline import order_sync as sync


def args(name, resume=False, size=1):
    return Namespace(checkpoint=name, resume=resume, batch_size=size, limit=None, drop=False)


def interrupt(engine, coll):
    with engine.begin() as db:
        db.exec_driver_sql("""
            INSERT INTO orders
            SELECT id, customer_id, order_status, order_purchase_timestamp, order_approved_at,
                   order_delivered_carrier_date, order_delivered_customer_date, order_estimated_delivery_date
            FROM orders CROSS JOIN (VALUES ('o2'), ('o3'), ('o4')) AS extra(id)
            WHERE order_id='o1'
        """)
        db.exec_driver_sql("UPDATE order_items SET price=11.25 WHERE order_id='o1'")
    write = bulk.write

    def wait_for_outage(target, ops, ids):
        if ids == ["o2"]:
            print("READY_TO_KILL_MONGO", flush=True)
            deadline = time.monotonic() + 90
            while not Path("/tmp/mongo-offline").exists():
                if time.monotonic() > deadline:
                    raise TimeoutError("Host did not signal outage")
                time.sleep(0.2)
        return write(target, ops, ids)

    with patch.object(bulk, "write", wait_for_outage):
        try:
            bulk.migrate(engine, coll, args("interrupted"))
        except bulk.PyMongoError as error:
            print("MONGO_OFFLINE", type(error).__name__, flush=True)
            return
    raise AssertionError("Expected a MongoDB connection failure")


def verify_all(engine, coll):
    with bulk.snapshot_connection(engine) as conn:
        ids = conn.execute(text("SELECT order_id FROM orders")).scalars().all()
        expected = {oid: bulk.fetch_document(conn, oid) for oid in ids}
    assert coll.count_documents({}) == len(expected)
    assert {doc["_id"]: doc for doc in coll.find()} == expected


def recovery(engine, coll):
    checkpoints = coll.database.migration_checkpoints
    assert checkpoints.find_one({"_id": "interrupted"})["last"] == "o1"
    assert coll.count_documents({}) == 1
    assert coll.find_one({"_id": "o1"})["items"][0]["price"] == Decimal128("11.25")
    assert bulk.migrate(engine, coll, args("interrupted", True)) == 0
    assert checkpoints.find_one({"_id": "interrupted"})["complete"]
    verify_all(engine, coll)
    print("VERIFIED Mongo restart, resumed after o1, four complete documents")

    # Make o3 require a real correction. An invalid replacement must leave it intact.
    old = coll.find_one({"_id": "o3"})
    with engine.begin() as db:
        db.exec_driver_sql("UPDATE orders SET order_status='shipped' WHERE order_id='o3'")
    build = bulk.build_order_document

    def invalid(*values):
        doc = build(*values)
        if doc["_id"] == "o3":
            del doc["customer"]
        return doc

    with patch.object(bulk, "build_order_document", invalid):
        assert bulk.migrate(engine, coll, args("rejected", size=2)) == 1
    assert checkpoints.find_one({"_id": "rejected"})["last"] == "o2"
    assert coll.find_one({"_id": "o3"}) == old
    assert bulk.migrate(engine, coll, args("rejected", True, 2)) == 0
    verify_all(engine, coll)
    print("VERIFIED failed > 0, checkpoint at o2, rejected replacement left old document intact")


def incremental(engine, coll):
    sync.install(engine)
    sync.install(engine)
    with engine.connect() as db:
        db.exec_driver_sql("UPDATE orders SET order_status='approved' WHERE order_id='o1'")
        db.rollback()
    assert sync.publish(engine) == 0
    before = {doc["_id"]: doc for doc in coll.find()}
    with engine.begin() as db:
        db.exec_driver_sql("UPDATE order_items SET price=25.50 WHERE order_id='o1'")
        db.exec_driver_sql("UPDATE orders SET order_status='shipped' WHERE order_id='o1'")
    assert sync.publish(engine) == 2
    # Both notifications read the latest committed snapshot. No second change is needed.
    assert sync.consume(engine, coll, 2) == 1
    after = {doc["_id"]: doc for doc in coll.find()}
    assert [key for key in before if before[key] != after[key]] == ["o1"]
    assert after["o1"]["items"][0]["price"] == Decimal128("25.50")
    assert after["o1"]["order_status"] == "shipped"
    verify_all(engine, coll)
    print("VERIFIED rollback emitted nothing, two events refreshed only o1")
    with engine.begin() as db:
        db.exec_driver_sql("DELETE FROM orders WHERE order_id='o4'")
    assert sync.publish(engine) == 1
    assert sync.consume(engine, coll, 1) == 1
    assert coll.find_one({"_id": "o4"}) is None
    verify_all(engine, coll)
    assert sync.publish(engine) == 0
    print("VERIFIED order deletion and drained outbox")


if __name__ == "__main__":
    if not __debug__ or os.getenv("DB_NAME") != "olist_ci" or os.getenv("MONGO_DB") != "olist_ci":
        raise SystemExit("Requires isolated CI fixture with assertions")
    import logging

    logging.basicConfig(level=logging.INFO)
    engine = bulk.pg_engine()
    client, coll = bulk.mongo_collection()
    try:
        if sys.argv[1:] == ["interrupt"]:
            interrupt(engine, coll)
        elif sys.argv[1:] == ["verify"]:
            recovery(engine, coll)
            incremental(engine, coll)
        else:
            raise SystemExit("Choose interrupt or verify")
    finally:
        client.close()
        engine.dispose()
