import os
from unittest.mock import MagicMock

import pytest

from olist_pipeline.ensure_indexes import CANDIDATES, PERMANENT, ensure_indexes


def test_permanent_indexes_are_known_and_order_status_is_excluded():
    assert set(PERMANENT) <= set(CANDIDATES)
    assert "idx_order_status" not in CANDIDATES


def test_ensure_indexes_creates_named_indexes():
    coll = MagicMock()
    coll.index_information.return_value = {"_id_": {}, "idx_customer_unique_id": {}}
    result = ensure_indexes(coll, ["idx_customer_unique_id"])
    coll.create_index.assert_called_once_with(
        "customer.customer_unique_id", name="idx_customer_unique_id"
    )
    assert result == ["_id_", "idx_customer_unique_id"]


@pytest.mark.skipif(not os.getenv("MONGO_HOST"), reason="needs MongoDB (MONGO_HOST unset)")
def test_ensure_indexes_is_idempotent_on_a_real_collection():
    from olist_pipeline.migrate_to_mongo import mongo_collection

    client, orders = mongo_collection()
    tmp = orders.database["orders_index_test"]  # temporary collection, never the real one
    try:
        tmp.drop()
        tmp.insert_one({"_id": "x", "customer": {"customer_unique_id": "u"}, "items": []})
        first = ensure_indexes(tmp, PERMANENT)
        second = ensure_indexes(tmp, PERMANENT)
        assert first == second
        assert "idx_customer_unique_id" in second
    finally:
        tmp.drop()
        client.close()