"""Exercise the key, calendar date and review-specific contract."""

import json
import unittest

from check_events import ROOT, validate
from jsonschema import ValidationError


class EventContract(unittest.TestCase):
    def test_lifecycle_and_invalid_records(self):
        first = json.loads((ROOT / "events.json").read_text())[0]
        key = first["order_id"]
        for name in ("created", "approved", "shipped", "delivered"):
            validate(key, dict(first, event_type=name, event_id=f"{key}:{name}"))
        review = dict(first, event_type="reviewed", review_id="b" * 32,
                      review_score=5, event_id=key + ":reviewed:" + "b" * 32)
        validate(key, review)
        invalid = [
            ("a" * 32, first),
            (key, dict(first, order_id="bad")),
            (key, dict(first, occurred_at="2018-02-31T00:00:00")),
            (key, dict(first, review_score=2)),
            (key, dict(review, review_score=6)),
            (key, dict(review, event_id=key + ":created")),
            (key, {k: v for k, v in review.items() if k != "review_id"}),
            (key, dict(first, schema_version=2)),
        ]
        for actual_key, event in invalid:
            with self.subTest(event=event), self.assertRaises((ValueError, ValidationError)):
                validate(actual_key, event)


if __name__ == "__main__":
    unittest.main()
