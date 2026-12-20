"""Replay historical Olist events in source-time order with seeded tie breaks."""

import argparse
import csv
import gzip
import json
import math
import random
import re
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

TOPIC = "olist.orders.lifecycle.v1"
FIELDS = {
    "created": "order_purchase_timestamp",
    "approved": "order_approved_at",
    "shipped": "order_delivered_carrier_date",
    "delivered": "order_delivered_customer_date",
}


def records(folder, name):
    path = folder / f"olist_{name}_dataset.csv"
    opener = open
    if path.with_suffix(".csv.gz").exists():
        path = path.with_suffix(".csv.gz")
        opener = gzip.open
    with opener(path, "rt", encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def identifier(value):
    if not re.fullmatch("[0-9a-f]{32}", value):
        raise ValueError("Invalid Olist ID")
    return value


def timestamp(value):
    return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")


def timeline(folder, seed):
    # One rank per order keeps equal-time events for the same order together.
    rng = random.Random(seed)
    ranks = {}
    entries = []
    for row in records(folder, "orders"):
        key = identifier(row["order_id"])
        if key in ranks:
            raise ValueError("Duplicate order")
        ranks[key] = rng.random()
        for priority, (kind, field) in enumerate(FIELDS.items()):
            if not row[field] and priority:
                continue
            entries.append((timestamp(row[field]), ranks[key], key, priority, kind, "", 0))
    reviews = set()
    for row in records(folder, "order_reviews"):
        key = identifier(row["order_id"])
        review = identifier(row["review_id"])
        score = int(row["review_score"])
        if key not in ranks or (key, review) in reviews or not 1 <= score <= 5:
            raise ValueError("Missing order, duplicate review or invalid score")
        reviews.add((key, review))
        entries.append((timestamp(row["review_answer_timestamp"]), ranks[key], key,
                        len(FIELDS), "reviewed", review, score))
    if not entries:
        raise ValueError("Empty replay")
    entries.sort()
    for when, _, key, _, kind, review, score in entries:
        event = dict(schema_version=1, order_id=key, event_type=kind,
                     occurred_at=when.isoformat(), event_id=f"{key}:{kind}")
        if review:
            event.update(review_id=review, review_score=score)
            event["event_id"] += ":" + review
        yield when, event


def replay(events, speed, send, clock=time.monotonic, sleep=time.sleep):
    if not math.isfinite(speed) or speed < 0:
        raise ValueError("Speed must be finite and nonnegative")
    counts = Counter()
    first = None
    for when, event in events:
        if first is None:
            first, start = when, clock()
        if speed:
            wait = start + (when - first).total_seconds() / speed - clock()
            if wait > 0:
                sleep(wait)
        send(event["order_id"], json.dumps(event, separators=(",", ":")))
        counts[event["event_type"]] += 1
    return counts


def publish(events, speed):
    from confluent_kafka import Producer

    producer = Producer({"bootstrap.servers": "kafka:9092", "enable.idempotence": True,
                         "acks": "all", "message.timeout.ms": 60000})
    delivered = 0
    failures = []

    def receipt(error, message):
        nonlocal delivered
        if error is not None:
            failures.append(str(error))
        else:
            delivered += 1

    def send(key, payload):
        while True:
            producer.poll(0)
            if failures:
                raise RuntimeError(failures[0])
            try:
                producer.produce(TOPIC, key=key, value=payload, on_delivery=receipt)
                return
            except BufferError:
                producer.poll(0.2)

    counts = replay(events, speed, send)
    remaining = producer.flush(65)
    if failures or remaining or delivered != counts.total():
        raise RuntimeError(f"Unconfirmed replay: {delivered} delivered, {remaining} pending, {failures[:1]}")
    print("ACKNOWLEDGED", delivered)
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("/data"))
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--speed", type=float, default=0, help="Source seconds per real second, 0 for unlimited")
    parser.add_argument("--publish", action="store_true", help="Write to the lab topic. Default is a dry run.")
    args = parser.parse_args()
    events = timeline(args.data, args.seed)
    if args.publish:
        counts = publish(events, args.speed)
    else:
        counts = replay(events, args.speed, lambda key, payload: None)
    print("EVENTS", counts.total(), dict(counts))


if __name__ == "__main__":
    main()
