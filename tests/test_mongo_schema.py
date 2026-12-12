import os

import pytest
from bson.decimal128 import Decimal128
from pymongo.errors import WriteError

from olist_pipeline.mongo_schema import apply_validator, order_schema
from olist_pipeline.mongo_transform import ORDER_DATE_FIELDS


def _valid_doc(oid="o1"):
    doc = {"_id": oid, "order_status": "delivered"}
    for field in ORDER_DATE_FIELDS:
        doc[field] = None
    doc["customer"] = {"customer_id": "c", "customer_unique_id": "u"}
    doc["items"] = [
        {
            "order_item_id": 1,
            "product_id": "p",
            "seller_id": "s",
            "price": Decimal128("1.00"),
            "freight_value": Decimal128("0.50"),
        }
    ]
    doc["payments"] = [{"payment_value": Decimal128("1.50")}]
    doc["reviews"] = [{"review_score": 5, "review_comment_title": None}]
    return doc


def test_schema_allows_null_for_every_order_date_field():
    props = order_schema()["properties"]
    for field in ORDER_DATE_FIELDS:
        assert "null" in props[field]["bsonType"]


@pytest.mark.skipif(not os.getenv("MONGO_HOST"), reason="needs MongoDB (MONGO_HOST unset)")
def test_validator_accepts_valid_and_rejects_invalid_documents():
    from olist_pipeline.migrate_to_mongo import mongo_collection

    client, orders = mongo_collection()
    db = orders.database
    name = "orders_validator_test"  # temporary collection, never the real one
    try:
        db.drop_collection(name)
        apply_validator(db, name)
        apply_validator(db, name)  # second call goes through collMod, must not fail
        coll = db[name]
        coll.insert_one(_valid_doc("ok"))

        bad_price = _valid_doc("bad-price")
        bad_price["items"][0]["price"] = 1.0  # float instead of Decimal128
        with pytest.raises(WriteError):
            coll.insert_one(bad_price)

        no_items = _valid_doc("no-items")
        del no_items["items"]
        with pytest.raises(WriteError):
            coll.insert_one(no_items)
    finally:
        db.drop_collection(name)
        client.close()