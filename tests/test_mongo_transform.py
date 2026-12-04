from datetime import datetime
from decimal import Decimal

import pandas as pd
import pytest
from bson.decimal128 import Decimal128

from olist_pipeline.mongo_transform import build_order_document


def make_order(**kw):
    row = {
        "order_id": "o1",
        "order_status": "delivered",
        "order_purchase_timestamp": datetime(2018, 2, 13, 22, 10, 21),
        "order_approved_at": datetime(2018, 2, 15, 3, 55, 52),
        "order_delivered_carrier_date": datetime(2018, 2, 20, 18, 23, 28),
        "order_delivered_customer_date": datetime(2018, 2, 26, 13, 55, 22),
        "order_estimated_delivery_date": datetime(2018, 3, 6),
    }
    row.update(kw)
    return row


def make_customer(**kw):
    row = {
        "customer_id": "c1",
        "customer_unique_id": "u1",
        "customer_zip_code_prefix": "06600",
        "customer_city": "jandira",
        "customer_state": "SP",
    }
    row.update(kw)
    return row


def make_item(n=1, **kw):
    row = {
        "order_item_id": n,
        "product_id": "p1",
        "seller_id": "s1",
        "shipping_limit_date": datetime(2018, 2, 21, 2, 55, 52),
        "price": Decimal("49.90"),
        "freight_value": Decimal("13.37"),
        "product_category_name": "ferramentas_jardim",
        "product_category_name_english": "garden_tools",
        "seller_city": "sao jose do rio preto",
        "seller_state": "SP",
    }
    row.update(kw)
    return row


def make_payment(n=1, **kw):
    row = {
        "payment_sequential": n,
        "payment_type": "boleto",
        "payment_installments": 1,
        "payment_value": Decimal("126.54"),
    }
    row.update(kw)
    return row


def make_review(rid="r1", **kw):
    row = {
        "review_id": rid,
        "review_score": 5,
        "review_comment_title": None,
        "review_comment_message": None,
        "review_creation_date": datetime(2018, 2, 27),
        "review_answer_timestamp": datetime(2018, 3, 2, 10, 20, 40),
    }
    row.update(kw)
    return row


def build(order=None, items=(), payments=(), reviews=()):
    return build_order_document(order or make_order(), make_customer(),
                                list(items), list(payments), list(reviews))


def test_document_shape():
    doc = build(items=[make_item()], payments=[make_payment()], reviews=[make_review()])
    assert doc["_id"] == "o1"
    assert doc["order_status"] == "delivered"
    assert len(doc) == 11
    assert doc["customer"] == {
        "customer_id": "c1",
        "customer_unique_id": "u1",
        "zip_code_prefix": "06600",
        "city": "jandira",
        "state": "SP",
    }
    assert len(doc["items"]) == 1 and len(doc["payments"]) == 1 and len(doc["reviews"]) == 1


def test_dates_are_plain_datetime_and_missing_become_none():
    order = make_order(
        order_purchase_timestamp=pd.Timestamp("2018-02-13 22:10:21"),
        order_approved_at=pd.NaT,
        order_delivered_carrier_date=None,
    )
    doc = build(order=order)
    assert type(doc["order_purchase_timestamp"]) is datetime
    assert doc["order_purchase_timestamp"] == datetime(2018, 2, 13, 22, 10, 21)
    assert doc["order_approved_at"] is None
    assert doc["order_delivered_carrier_date"] is None


def test_money_is_decimal128_with_exact_value():
    doc = build(
        items=[make_item(price=Decimal("49.90"), freight_value=19.99)],
        payments=[make_payment(payment_value=Decimal("126.54"))],
    )
    price = doc["items"][0]["price"]
    assert isinstance(price, Decimal128)
    assert price.to_decimal() == Decimal("49.90")
    assert str(price) == "49.90"
    assert str(doc["items"][0]["freight_value"]) == "19.99"  # float input stays exact
    assert isinstance(doc["payments"][0]["payment_value"], Decimal128)


def test_empty_arrays_are_present():
    doc = build()
    assert doc["items"] == []
    assert doc["payments"] == []
    assert doc["reviews"] == []


def test_items_and_payments_are_sorted():
    doc = build(
        items=[make_item(3), make_item(1), make_item(2)],
        payments=[make_payment(2), make_payment(1)],
    )
    assert [i["order_item_id"] for i in doc["items"]] == [1, 2, 3]
    assert [p["payment_sequential"] for p in doc["payments"]] == [1, 2]


def test_reviews_sorted_by_date_then_id_and_missing_date_last():
    reviews = [
        make_review("c", review_creation_date=None),
        make_review("b", review_creation_date=datetime(2018, 2, 27)),
        make_review("a", review_creation_date=datetime(2018, 2, 27)),
        make_review("z", review_creation_date=datetime(2018, 2, 20)),
    ]
    doc = build(reviews=reviews)
    assert [r["review_id"] for r in doc["reviews"]] == ["z", "a", "b", "c"]


@pytest.mark.parametrize("english, portuguese, expected", [
    ("garden_tools", "ferramentas_jardim", "garden_tools"),
    (None, "categoria_sem_traducao", "categoria_sem_traducao"),
    (float("nan"), "categoria_sem_traducao", "categoria_sem_traducao"),
    (None, None, "unknown"),
])
def test_category_coalesce(english, portuguese, expected):
    item = make_item(product_category_name=portuguese,
                     product_category_name_english=english)
    assert build(items=[item])["items"][0]["product_category"] == expected


def test_null_comment_keeps_the_key():
    review = build(reviews=[make_review()])["reviews"][0]
    assert "review_comment_title" in review
    assert review["review_comment_title"] is None
    assert review["review_comment_message"] is None