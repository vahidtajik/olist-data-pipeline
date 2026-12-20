"""Exercise the replay clock and check broker results against the synthetic source."""

import json
import sys
import unittest
from collections import defaultdict
from pathlib import Path

from check_events import validate
from producer import replay, timeline

FIXTURE = Path(__file__).resolve().parent / "fixture"
A, B = "a" * 32, "b" * 32


class ReplayTests(unittest.TestCase):
    def test_ties_and_absent_steps(self):
        events = [event for _, event in timeline(FIXTURE, 42)]
        self.assertEqual(events, [event for _, event in timeline(FIXTURE, 42)])
        self.assertEqual(events[0]["order_id"], B)
        self.assertEqual(next(timeline(FIXTURE, 1))[1]["order_id"], A)
        self.assertEqual([event["event_type"] for event in events],
                         ["created", "created", "approved", "shipped", "delivered", "reviewed", "reviewed"])
        self.assertEqual([event.get("review_id") for event in events[-2:]], ["c" * 32, "d" * 32])
        self.assertEqual(len({e["event_id"] for e in events}), 7)
        for event in events:
            validate(event["order_id"], event)

    def test_acceleration_and_unlimited(self):
        now = [0.0]
        sent = []

        def advance(seconds):
            now[0] += seconds

        counts = replay(timeline(FIXTURE, 42), 60, lambda k, v: sent.append(now[0]),
                        clock=lambda: now[0], sleep=advance)
        self.assertEqual(sent, [0, 0, 0, 1, 2, 3, 3])
        self.assertEqual(counts.total(), 7)
        replay(timeline(FIXTURE, 42), 0, lambda k, v: None, sleep=self.fail)
        for bad in (-1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                replay([], bad, None)


def verify_broker():
    expected = defaultdict(list)
    for _, event in timeline(FIXTURE, 42):
        expected[event["order_id"]].append(event)
    actual = defaultdict(list)
    partitions = {}
    last = {}
    for line in sys.stdin.read().splitlines():
        partition, offset, key, payload = line.split("|", 3)
        if key == "00112233445566778899aabbccddeeff":
            continue  # TASK-314 persistence probe, verified separately
        event = json.loads(payload)
        validate(key, event)
        number = int(offset.removeprefix("Offset:"))
        if partitions.setdefault(key, partition) != partition or number <= last.get(key, -1):
            raise ValueError("Order moved partitions or offsets did not increase")
        last[key] = number
        actual[key].append(event)
    if actual != expected:
        raise ValueError("Replay missing, duplicated or out of order")
    print("VERIFIED 7 replay events across 2 order keys, including 2 reviews")


if __name__ == "__main__":
    if sys.argv[1:] == ["--verify"]:
        verify_broker()
    else:
        unittest.main()
