"""Check the v1 lab samples and compare the records after broker recreation."""

import json
import sys
from datetime import datetime
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent
schema = json.loads((ROOT / "lifecycle-v1.schema.json").read_text())
Draft202012Validator.check_schema(schema)
validator = Draft202012Validator(schema)


def validate(key, event):
    validator.validate(event)
    datetime.fromisoformat(event["occurred_at"])
    suffix = ":" + event["review_id"] if event["event_type"] == "reviewed" else ""
    if key != event["order_id"] or event["event_id"] != key + ":" + event["event_type"] + suffix:
        raise ValueError("Inconsistent key, event type or identity")


def main():
    events = json.loads((ROOT / "events.json").read_text())
    key = events[0]["order_id"]
    for event in events:
        validate(key, event)
    if sys.argv[1:] == ["--verify"]:
        records = sys.stdin.read().splitlines()
        partitions = set()
        for index, (line, expected) in enumerate(zip(records, events, strict=True)):
            partition, offset, actual_key, payload = line.split("|", 3)
            actual = json.loads(payload)
            validate(actual_key, actual)
            if actual != expected or offset != f"Offset:{index}":
                raise ValueError(f"Unexpected offset or content: {line}")
            partitions.add(partition)
        if len(partitions) != 1 or not partitions <= {f"Partition:{n}" for n in range(3)}:
            raise ValueError(f"Unexpected partitions: {partitions}")
        print("VERIFIED broker recreation, keys, schema, order and offsets", partitions.pop())
    else:
        for event in events:
            print(key + "|" + json.dumps(event, separators=(",", ":")))


if __name__ == "__main__":
    main()
