import logging
from unittest.mock import MagicMock

import pytest
from pymongo.errors import AutoReconnect, BulkWriteError
from sqlalchemy.exc import OperationalError

from olist_pipeline import migrate_to_mongo as migration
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


@pytest.fixture
def pipeline(monkeypatch):
    db = MagicMock()
    monkeypatch.setattr("sys.argv", ["migrate_to_mongo.py"])
    monkeypatch.setattr(migration, "pg_engine", lambda: db.engine)
    monkeypatch.setattr(migration, "mongo_collection", lambda: (db.client, db.coll))
    monkeypatch.setattr(migration, "apply_validator", db.validator)
    monkeypatch.setattr(migration, "fetch_batch", db.fetch)
    monkeypatch.setattr(migration, "build_order_document", db.transform)
    db.batch = ([{"order_id": "a", "customer_id": "c"}], {"c": {}}, {}, {}, {})
    db.empty = ([], {}, {}, {}, {})
    db.transform.return_value = {"_id": "a"}
    db.coll.bulk_write.return_value = MagicMock(upserted_count=1, modified_count=0)
    return db


def test_transform_failure_counted_in_batch_and_final_status(pipeline, caplog):
    pipeline.batch[0].append({"order_id": "b", "customer_id": "missing"})
    pipeline.fetch.side_effect = [pipeline.batch, pipeline.empty]
    with caplog.at_level(logging.INFO):
        assert migration.main() == 1
    assert "batch 1: orders=2 inserted=1 modified=0 failed=1" in caplog.text
    assert "FAILED " in caplog.text
    assert "DONE " not in caplog.text
    pipeline.coll.bulk_write.assert_called_once()


@pytest.mark.parametrize("reason", ["empty", "read_error", "bad_order"])
def test_drop_keeps_collection_if_first_batch_unusable(pipeline, monkeypatch, reason):
    monkeypatch.setattr("sys.argv", ["migrate_to_mongo.py", "--drop"])
    pipeline.fetch.return_value = pipeline.empty
    if reason == "read_error":
        pipeline.fetch.side_effect = OperationalError("select", {}, RuntimeError())
    if reason == "bad_order":
        pipeline.fetch.return_value = pipeline.batch
        pipeline.transform.side_effect = ValueError()
    assert migration.main() == 1
    pipeline.coll.drop.assert_not_called()
    pipeline.coll.bulk_write.assert_not_called()
    pipeline.validator.assert_not_called()
    pipeline.engine.dispose.assert_called_once()
    pipeline.client.close.assert_called_once()


def test_drop_runs_only_once_for_multiple_batches(pipeline, monkeypatch):
    monkeypatch.setattr("sys.argv", ["migrate_to_mongo.py", "--drop"])
    pipeline.fetch.side_effect = [pipeline.batch, pipeline.batch, pipeline.empty]
    assert migration.main() == 0
    pipeline.coll.drop.assert_called_once()
    pipeline.validator.assert_called_once()
    assert pipeline.coll.bulk_write.call_count == 2


def test_connection_loss_stops_migration_and_closes_clients(pipeline, caplog):
    pipeline.fetch.side_effect = [pipeline.batch, pipeline.batch, pipeline.empty]
    pipeline.coll.bulk_write.side_effect = [pipeline.coll.bulk_write.return_value, AutoReconnect("sensitive")]
    assert migration.main() == 1
    assert "AutoReconnect" in caplog.text
    assert "sensitive" not in caplog.text
    assert pipeline.fetch.call_count == 2
    pipeline.coll.count_documents.assert_not_called()
    pipeline.client.close.assert_called_once()
    pipeline.engine.dispose.assert_called_once()


def test_drop_requires_exact_flag(pipeline, monkeypatch):
    monkeypatch.setattr("sys.argv", ["migrate_to_mongo.py", "--dr"])
    with pytest.raises(SystemExit) as exc:
        migration.main()
    assert exc.value.code == 2
    pipeline.coll.drop.assert_not_called()
