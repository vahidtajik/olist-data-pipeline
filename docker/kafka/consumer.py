"""One lab consumer. Advance offsets only after a durable sink acknowledgement."""

import argparse
import json
import os
import time
from collections import Counter

from check_events import validate
from confluent_kafka import Consumer, KafkaException, Producer, TopicPartition
from jsonschema import ValidationError
from pymongo import MongoClient
from pymongo.write_concern import WriteConcern

BROKERS = "kafka:9092"
TOPIC = "olist.orders.lifecycle.v1"
DLQ = TOPIC + ".dlq"
GROUP = "olist-mongo-events-v1"


def mongo_client():
    return MongoClient("stream-mongo", username="stream", password=os.environ["STREAM_PASSWORD"],
                       authSource="admin", serverSelectionTimeoutMS=10000, timeoutMS=20000)


def collection(client):
    return client.olist_stream.get_collection("order_events", write_concern=WriteConcern(w=1, j=True))


def persist(store, event):
    # Never replace a previously accepted observation with a conflicting replay.
    identity = {"_id": event["event_id"]}
    result = store.update_one(identity, {"$setOnInsert": {"event": event}}, upsert=True)
    if result.upserted_id is not None:
        return "inserted"
    existing = store.find_one(identity)
    if existing is None:
        raise RuntimeError("Stored event disappeared before acknowledgement")
    return "duplicate" if existing["event"] == event else "identity_conflict"


def decode(message):
    if message.key() is None or message.value() is None:
        raise ValueError("Missing key or value")
    event = json.loads(message.value().decode("utf-8"))
    validate(message.key().decode("utf-8"), event)
    return event


def reject(reader, writer, message, next_offset, reason):
    # Keep untrusted payloads out of the dead-letter topic and logs.
    origin = dict(topic=message.topic(), partition=message.partition(), offset=message.offset())
    key = f"{message.topic()}:{message.partition()}:{message.offset()}"
    writer.begin_transaction()
    try:
        writer.produce(DLQ, key=key, value=json.dumps(dict(origin, reason=reason)))
        writer.send_offsets_to_transaction([next_offset], reader.consumer_group_metadata(), 30)
        writer.commit_transaction(30)
    except (KafkaException, BufferError):
        writer.abort_transaction(30)
        raise


def process(reader, writer, store, message):
    position = TopicPartition(message.topic(), message.partition(), message.offset() + 1)
    try:
        event = decode(message)
    except (ValueError, ValidationError, RecursionError):
        reject(reader, writer, message, position, "invalid_event")
        return "invalid_event"
    outcome = persist(store, event)
    if outcome == "identity_conflict":
        reject(reader, writer, message, position, outcome)
    else:
        committed = reader.commit(offsets=[position], asynchronous=False)
        if not committed or any(part.error for part in committed):
            raise RuntimeError("Offset commit failed")
    return outcome


def consume(limit=0, idle_timeout=0):
    writer = Producer({"bootstrap.servers": BROKERS, "transactional.id": GROUP + "-dlq-0",
                       "allow.auto.create.topics": False})
    writer.init_transactions(60)
    reader = Consumer({"bootstrap.servers": BROKERS, "group.id": GROUP,
                       "enable.auto.commit": False, "enable.auto.offset.store": False,
                       "auto.offset.reset": "earliest", "isolation.level": "read_committed",
                       "allow.auto.create.topics": False, "session.timeout.ms": 15000})
    counts = Counter()
    try:
        with mongo_client() as client:
            client.admin.command("ping")
            store = collection(client)
            reader.subscribe([TOPIC])
            last = time.monotonic()
            while not limit or counts.total() < limit:
                msg = reader.poll(1)
                if msg is None:
                    if idle_timeout and time.monotonic() - last > idle_timeout:
                        raise TimeoutError("Expected more Kafka records")
                    continue
                if msg.error():
                    raise KafkaException(msg.error())
                counts[process(reader, writer, store, msg)] += 1
                last = time.monotonic()
    finally:
        reader.close()
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0, help="Stop after N messages, zero tails the stream")
    args = parser.parse_args()
    if args.limit < 0:
        parser.error("--limit must be nonnegative")
    print(dict(consume(args.limit, 60 if args.limit else 0)))
