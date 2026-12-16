import os
from datetime import datetime
from uuid import uuid4

import pytest
from pymongo.errors import WriteError

from olist_pipeline.mongo_schema import apply_validator, order_schema
from olist_pipeline.mongo_transform import ORDER_DATE_FIELDS, build_order_document


def _valid_doc(oid="o1"):
    date = datetime(2018, 1, 1)
    order = dict.fromkeys(ORDER_DATE_FIELDS)
    order.update(order_id=oid, order_status="delivered", order_purchase_timestamp=date,
                 order_estimated_delivery_date=date)
    customer = dict(customer_id="c", customer_unique_id="u", customer_zip_code_prefix="00123",
                    customer_city="city", customer_state="SP")
    item = dict(order_item_id=1, product_id="p", seller_id="s", price="1.00",
                freight_value="0.50", shipping_limit_date=date)
    payment = dict(payment_sequential=1, payment_type="credit_card",
                   payment_installments=0, payment_value="0.00")
    review = dict(review_id="r", review_score=5, review_comment_title=None, review_comment_message=None,
                  review_creation_date=date, review_answer_timestamp=date)
    return build_order_document(order, customer, [item], [payment], [review])


def test_validator_requires_every_key_emitted_by_transform():
    def check(schema, value):
        if isinstance(value, dict):
            assert set(schema["required"]) == set(schema["properties"]) == set(value)
            for key, child in value.items():
                check(schema["properties"][key], child)
        elif isinstance(value, list):
            check(schema["items"], value[0])

    check(order_schema(), _valid_doc())


def test_nullable_dates_match_source():
    props = order_schema()["properties"]
    for field in ORDER_DATE_FIELDS:
        if field in {"order_purchase_timestamp", "order_estimated_delivery_date"}:
            assert props[field]["bsonType"] == "date"
        else:
            assert "null" in props[field]["bsonType"]


def test_validator_bounds_and_enums():
    props = order_schema()["properties"]
    score = props["reviews"]["items"]["properties"]["review_score"]
    assert (score["minimum"], score["maximum"]) == (1, 5)
    assert "canceled" in props["order_status"]["enum"]
    payment = props["payments"]["items"]["properties"]
    assert "not_defined" in payment["payment_type"]["enum"]
    assert "minimum" not in payment["payment_installments"]


@pytest.mark.skipif(not os.getenv("MONGO_HOST"), reason="needs MongoDB (MONGO_HOST unset)")
def test_validator_accepts_valid_and_rejects_invalid_documents():
    from olist_pipeline.migrate_to_mongo import mongo_collection

    client, orders = mongo_collection()
    name = "orders_validator_test_" + uuid4().hex
    db = orders.database
    with client:
        apply_validator(db, name)
        coll = db[name]
        try:
            coll.insert_one(_valid_doc())
            apply_validator(db, name)  # collMod on an existing collection
            empty = _valid_doc("empty")
            empty.update(items=[], payments=[], reviews=[])
            coll.insert_one(empty)
            changes = [
                {"$unset": {"items": ""}},
                {"$unset": {"order_approved_at": ""}},
                {"$set": {"order_status": "invalid"}},
                {"$set": {"order_purchase_timestamp": None}},
                {"$set": {"order_estimated_delivery_date": None}},
                {"$set": {"customer.zip_code_prefix": "12A45"}},
                {"$set": {"items.0.price": 1.0}},
                {"$set": {"items.0.shipping_limit_date": None}},
                {"$set": {"payments": [{}]}},
                {"$set": {"payments.0.payment_type": "invalid"}},
                {"$set": {"payments.0.payment_value": 0.0}},
                {"$set": {"reviews": [{}]}},
                {"$set": {"reviews.0.review_score": 0}},
                {"$set": {"reviews.0.review_score": 6}},
                {"$set": {"reviews.0.review_score": 2.5}},
                {"$unset": {"reviews.0.review_id": ""}},
            ]
            for change in changes:
                with pytest.raises(WriteError) as rejected:
                    coll.update_one({"_id": "o1"}, change)
                assert rejected.value.code == 121, change
            bad = _valid_doc("missing-payment")
            del bad["payments"][0]["payment_value"]
            with pytest.raises(WriteError) as rejected:
                coll.insert_one(bad)
            assert rejected.value.code == 121
            assert coll.count_documents({}) == 2
        finally:
            coll.drop()


@pytest.mark.skipif(not os.getenv("MONGO_HOST"), reason="needs MongoDB (MONGO_HOST unset)")
def test_existing_orders_match_current_schema():
    # collMod checks subsequent writes only. Inspect stored documents as well.
    from olist_pipeline.migrate_to_mongo import mongo_collection

    client, orders = mongo_collection()
    with client:
        invalid = orders.count_documents({"$nor": [{"$jsonSchema": order_schema()}]})
        assert invalid == 0, f"{invalid} stored orders violate the current validator"
