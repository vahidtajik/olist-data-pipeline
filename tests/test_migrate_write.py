import logging
from unittest.mock import MagicMock

from pymongo.errors import BulkWriteError

from olist_pipeline.migrate_to_mongo import write


def test_write_logs_each_failed_operation_and_counts_it(caplog):
    details = {
        "nUpserted": 1,
        "nModified": 0,
        "writeErrors": [
            {"index": 1, "code": 11000, "errmsg": "duplicate key", "op": {"secret": "do-not-log"}},
        ],
    }
    coll = MagicMock()
    coll.bulk_write.side_effect = BulkWriteError(details)
    with caplog.at_level(logging.ERROR):
        result = write(coll, ["op0", "op1"], ["order-a", "order-b"])
    assert result == (1, 0, 1)
    assert "order-b" in caplog.text
    assert "11000" in caplog.text
    assert "do-not-log" not in caplog.text


def test_write_returns_counts_on_success():
    coll = MagicMock()
    coll.bulk_write.return_value = MagicMock(upserted_count=2, modified_count=3)
    assert write(coll, ["a", "b"], ["x", "y"]) == (2, 3, 0)