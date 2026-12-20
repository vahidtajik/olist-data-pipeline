"""Destructive only inside the disposable smoke fixture. Kill a real consumer process."""

import json
import signal
import subprocess
import sys
import time
from pathlib import Path

from confluent_kafka import Consumer, KafkaError, Producer, TopicPartition
from consumer import BROKERS, DLQ, GROUP, TOPIC, collection, consume, mongo_client
from producer import timeline

ROOT = Path(__file__).resolve().parent


def crash_after_write():
    import os

    import consumer

    save = consumer.persist

    def interrupt(store, event):
        assert save(store, event) == "inserted"
        print("SIGKILL after acknowledged insert, before offset commit", flush=True)
        os.kill(os.getpid(), signal.SIGKILL)

    consumer.persist = interrupt
    consume(1, 60)
    raise AssertionError("Crash point was not reached")


def inspect_offsets(finished):
    probe = Consumer({"bootstrap.servers": BROKERS, "group.id": GROUP,
                      "enable.auto.commit": False})
    try:
        parts = [TopicPartition(TOPIC, n) for n in range(3)]
        committed = probe.committed(parts, timeout=20)
        total = 0
        for part in committed:
            low, high = probe.get_watermark_offsets(part, timeout=20)
            assert low == 0
            assert not part.error
            if finished and high:
                assert part.offset == high, (part, high)
            else:
                assert part.offset < 0, part
            total += high
        assert total == (12 if finished else 9), total
    finally:
        probe.close()


def inject(event):
    writer = Producer({"bootstrap.servers": BROKERS, "enable.idempotence": True})
    receipts = []

    def record(error, msg):
        receipts.append((error, msg.partition(), msg.offset()))

    conflict = dict(event, occurred_at="2018-01-02T10:00:00")
    for value in (json.dumps(event), "{broken", json.dumps(conflict)):
        writer.produce(TOPIC, key=event["order_id"], value=value, on_delivery=record)
    assert writer.flush(30) == 0
    assert len(receipts) == 3 and not any(row[0] for row in receipts)
    return {f"{TOPIC}:{p}:{offset}": reason for (_, p, offset), reason in
            zip(receipts[1:], ["invalid_event", "identity_conflict"], strict=True)}


def check_dlq(expected):
    audit = Consumer({"bootstrap.servers": BROKERS, "group.id": "olist-dlq-audit",
                      "isolation.level": "read_committed", "enable.partition.eof": True,
                      "enable.auto.commit": False})
    try:
        audit.assign([TopicPartition(DLQ, 0, 0)])
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            msg = audit.poll(1)
            if msg is None:
                continue
            if msg.error():
                assert msg.error().code() == KafkaError._PARTITION_EOF, msg.error()
                break
            value = json.loads(msg.value())
            key = msg.key().decode()
            assert set(value) == {"topic", "partition", "offset", "reason"}
            assert key == f"{value['topic']}:{value['partition']}:{value['offset']}"
            assert expected.pop(key) == value["reason"]
        else:
            raise TimeoutError("DLQ did not reach the end")
        assert not expected
    finally:
        audit.close()


def drill():
    events = json.loads((ROOT / "events.json").read_text())
    events.extend(event for _, event in timeline(ROOT / "fixture", 42))
    expected = {e["event_id"]: e for e in events}
    assert len(expected) == 9
    with mongo_client() as client:
        store = collection(client)
        assert store.count_documents({}) == 0
        child = subprocess.run([sys.executable, "-B", __file__, "--crash"], timeout=150, check=False)
        assert child.returncode == -signal.SIGKILL, child.returncode
        assert store.count_documents({}) == 1
        inspect_offsets(False)
        errors = inject(events[0])
        counts = consume(12, 90)
        print("Recovered", dict(counts), flush=True)
        assert counts == {"inserted": 8, "duplicate": 2, "invalid_event": 1, "identity_conflict": 1}
        assert store.count_documents({}) == 9
        assert {row["_id"]: row["event"] for row in store.find()} == expected
        inspect_offsets(True)
        check_dlq(errors)
        print("VERIFIED 12 source records, 9 unique documents, 2 replays, 2 DLQ, no missing events")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    if sys.argv[1:] == ["--crash"]:
        crash_after_write()
    else:
        drill()
