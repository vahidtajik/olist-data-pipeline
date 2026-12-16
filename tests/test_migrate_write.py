import logging
from unittest.mock import MagicMock

import pytest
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

@pytest.mark.parametrize("with_write_error", [False, True])
def test_unconfirmed_batch_aborts_without_exposing_details(with_write_error, caplog):
    errors = [{"index": 0, "code": 11000, "errmsg": "duplicate key"}] if with_write_error else []
    coll = MagicMock()
    coll.bulk_write.side_effect = BulkWriteError({
        "nUpserted": 1,
        "writeErrors": errors,
        "writeConcernErrors": [{"code": 64, "errmsg": "private-detail"}],
    })
    with pytest.raises(SystemExit, match="outcome uncertain") as exc:
        write(coll, ["a", "b"], ["order-a", "order-b"])
    assert "64" in str(exc.value)
    assert "private-detail" not in str(exc.value) + caplog.text
    assert ("order-a" in caplog.text) == with_write_error


def test_bulk_exception_without_details_cannot_report_success():
    coll = MagicMock()
    coll.bulk_write.side_effect = BulkWriteError({})
    with pytest.raises(SystemExit, match="outcome uncertain"):
        write(coll, ["a"], ["order-a"])
