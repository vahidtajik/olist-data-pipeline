"""Publish committed change notifications and refresh one order at a time."""

import argparse
import json
import time
from pathlib import Path

from confluent_kafka import Consumer, KafkaException, Producer
from pymongo.write_concern import WriteConcern
from sqlalchemy import text

from olist_pipeline.migrate_to_mongo import (
    fetch_document,
    mongo_collection,
    pg_engine,
    snapshot_connection,
)
from olist_pipeline.mongo_schema import apply_validator

TOPIC = "olist.orders.refresh.v1"
GROUP = "olist-order-projection-v1"
BROKERS = "kafka:9092"


def install(engine):
    script = Path(__file__).resolve().parents[2] / "sql/06_order_outbox.sql"
    with engine.begin() as db:
        # No driver parameters: the PL/pgSQL format string contains %I.
        db.exec_driver_sql(script.read_text(encoding="utf8"), execution_options={"no_parameters": True})


def publish(engine):
    """Poll unsent rows rather than treating sequence allocation as commit order."""
    producer = Producer({"bootstrap.servers": BROKERS, "enable.idempotence": True,
                         "acks": "all", "message.timeout.ms": 30000})
    count = 0
    while True:
        with engine.begin() as conn:
            row = conn.execute(text("""
                SELECT event_id, order_id FROM olist_ops.order_outbox
                WHERE published_at IS NULL ORDER BY event_id LIMIT 1 FOR UPDATE
            """)).first()
            if row is None:
                return count
            receipts = []
            producer.produce(TOPIC, key=row.order_id, value=json.dumps(dict(row._mapping)),
                             on_delivery=lambda error, message: receipts.append(error))
            if producer.flush(35) or receipts != [None]:
                raise RuntimeError("Kafka delivery unconfirmed, retaining pending event")
            conn.execute(text("""
                UPDATE olist_ops.order_outbox SET published_at=clock_timestamp()
                WHERE event_id=:id
            """), {"id": row.event_id})
        count += 1


def refresh(engine, coll, oid):
    # Read the current state. An old notification cannot write an old payload.
    with snapshot_connection(engine) as conn:
        document = fetch_document(conn, oid)
    key = {"_id": oid}
    if document is None:
        return coll.delete_one(key).deleted_count
    result = coll.replace_one(key, document, upsert=True)
    return result.modified_count + int(result.upserted_id is not None)


def consume(engine, coll, limit):
    reader = Consumer({"bootstrap.servers": BROKERS, "group.id": GROUP,
                       "auto.offset.reset": "earliest", "enable.auto.commit": False,
                       "enable.auto.offset.store": False, "allow.auto.create.topics": False})
    modified = 0
    coll = coll.with_options(write_concern=WriteConcern(w=1, j=True))
    try:
        reader.subscribe([TOPIC])
        for _ in range(limit):
            deadline = time.monotonic() + 60
            msg = reader.poll(1)
            while msg is None and time.monotonic() < deadline:
                msg = reader.poll(1)
            if msg is None:
                raise TimeoutError("No refresh message received")
            if msg.error():
                raise KafkaException(msg.error())
            event = json.loads(msg.value())
            oid = event["order_id"]
            if not isinstance(oid, str) or not oid or oid.encode() != msg.key():
                raise ValueError("Invalid order key, leaving offset unchanged")
            modified += refresh(engine, coll, oid)
            positions = reader.commit(message=msg, asynchronous=False)
            if not positions or any(position.error for position in positions):
                raise RuntimeError("Refresh offset commit failed")
    finally:
        reader.close()
    return modified


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["install", "publish", "consume"])
    parser.add_argument("--limit", type=int, default=1)
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be positive")
    engine = pg_engine()
    try:
        if args.command == "install":
            install(engine)
        elif args.command == "publish":
            print("Published", publish(engine))
        else:
            client, orders = mongo_collection()
            with client:
                apply_validator(orders.database, orders.name)
                print("Changed", consume(engine, orders, args.limit))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
