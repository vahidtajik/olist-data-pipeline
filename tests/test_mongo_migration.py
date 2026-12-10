import os
from datetime import datetime
from decimal import Decimal

import pytest
from dotenv import load_dotenv
from pymongo import MongoClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

load_dotenv(override=True)

SAMPLE_ID = "0008288aa423d2a3f00fcb17cd7d8719"


@pytest.fixture(scope="module")
def pg():
    url = URL.create(
        drivername="postgresql+psycopg",
        username=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        host=os.getenv("DB_HOST"),
        port=int(os.getenv("DB_PORT")),
        database=os.getenv("DB_NAME"),
    )
    with create_engine(url).connect() as c:
        yield c


@pytest.fixture(scope="module")
def orders():
    # MongoDB only exists inside Docker. Outside it these tests are skipped.
    # If MONGO_HOST is set but the server is unreachable, ping() raises and the tests FAIL on purpose.
    if not os.getenv("MONGO_HOST"):
        pytest.skip("MONGO_HOST is not set (MongoDB tests run inside Docker)")
    client = MongoClient(
        host=os.getenv("MONGO_HOST"),
        port=int(os.getenv("MONGO_PORT", "27017")),
        username=os.getenv("MONGO_USER"),
        password=os.getenv("MONGO_PASSWORD"),
        authSource="admin",
        serverSelectionTimeoutMS=3000,
    )
    client.admin.command("ping")
    yield client[os.getenv("MONGO_DB")]["orders"]
    client.close()


def scalar(pg, sql):
    return pg.execute(text(sql)).scalar()


def mongo_array_total(orders, array_name):
    r = list(orders.aggregate([
        {"$group": {"_id": None, "n": {"$sum": {"$size": f"${array_name}"}}}}
    ]))
    return r[0]["n"] if r else 0


def mongo_money_total(orders, array_name, field):
    r = list(orders.aggregate([
        {"$unwind": f"${array_name}"},
        {"$group": {"_id": None, "s": {"$sum": f"${array_name}.{field}"}}},
    ]))
    return r[0]["s"].to_decimal()


def test_order_count_matches_postgres(pg, orders):
    n = orders.count_documents({})
    assert n == scalar(pg, "SELECT count(*) FROM orders")
    assert n == 99441


def test_same_order_ids_as_postgres(pg, orders):
    mongo_ids = [d["_id"] for d in orders.find({}, {"_id": 1})]
    pg_ids = [r[0] for r in pg.execute(text("SELECT order_id FROM orders"))]
    assert len(mongo_ids) == len(set(mongo_ids))
    assert set(mongo_ids) == set(pg_ids)


@pytest.mark.parametrize("array_name, table, expected", [
    ("items", "order_items", 112650),
    ("payments", "order_payments", 103886),
    ("reviews", "order_reviews", 99224),
])
def test_embedded_row_counts(pg, orders, array_name, table, expected):
    n = mongo_array_total(orders, array_name)
    assert n == scalar(pg, f"SELECT count(*) FROM {table}")
    assert n == expected


@pytest.mark.parametrize("array_name, field, table", [
    ("items", "price", "order_items"),
    ("items", "freight_value", "order_items"),
    ("payments", "payment_value", "order_payments"),
])
def test_money_totals_match_postgres(pg, orders, array_name, field, table):
    expected = scalar(pg, f"SELECT sum({field}) FROM {table}")
    assert mongo_money_total(orders, array_name, field) == expected


@pytest.mark.parametrize("array_name, table", [
    ("items", "order_items"),
    ("payments", "order_payments"),
    ("reviews", "order_reviews"),
])
def test_orders_without_rows_have_empty_arrays(pg, orders, array_name, table):
    expected = scalar(
        pg,
        f"SELECT count(*) FROM orders o WHERE NOT EXISTS "
        f"(SELECT 1 FROM {table} t WHERE t.order_id = o.order_id)",
    )
    assert orders.count_documents({array_name: {"$size": 0}}) == expected
    assert orders.count_documents({array_name: {"$exists": False}}) == 0


def test_purchase_timestamp_is_date_type(orders):
    assert orders.count_documents(
        {"order_purchase_timestamp": {"$not": {"$type": "date"}}}) == 0


def test_money_fields_are_decimal_type(orders):
    for array_name, field in [("items", "price"), ("items", "freight_value"),
                              ("payments", "payment_value")]:
        bad = list(orders.aggregate([
            {"$unwind": f"${array_name}"},
            {"$match": {f"{array_name}.{field}": {"$not": {"$type": "decimal"}}}},
            {"$count": "n"},
        ]))
        assert bad == [], f"{array_name}.{field} has non-decimal values"


def test_spot_check_sample_order(orders):
    d = orders.find_one({"_id": SAMPLE_ID})
    assert d is not None
    assert d["order_status"] == "delivered"
    assert d["order_purchase_timestamp"] == datetime(2018, 2, 13, 22, 10, 21)
    assert d["customer"]["customer_unique_id"] == "9e4159995424971423b98c4a8bc11529"
    assert d["customer"]["zip_code_prefix"] == "06600"
    assert [i["order_item_id"] for i in d["items"]] == [1, 2]
    assert all(i["product_category"] == "garden_tools" for i in d["items"])
    assert d["items"][0]["price"].to_decimal() == Decimal("49.90")
    assert d["payments"][0]["payment_value"].to_decimal() == Decimal("126.54")
    assert d["reviews"][0]["review_score"] == 5
    assert d["reviews"][0]["review_comment_title"] is None