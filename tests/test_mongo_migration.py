import os
from datetime import datetime
from decimal import Decimal

import pytest
from bson.decimal128 import Decimal128
from dotenv import load_dotenv
from pymongo import MongoClient
from sqlalchemy import bindparam, text

from olist_pipeline.config import pg_engine

load_dotenv(override=True)

SAMPLE_ID = "0008288aa423d2a3f00fcb17cd7d8719"


@pytest.fixture(scope="module")
def pg():
    with pg_engine().connect() as c:
        yield c.execution_options(isolation_level="REPEATABLE READ")


@pytest.fixture(scope="module")
def orders():
    # A missing MongoDB endpoint skips integration checks.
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

SAMPLE_N = 1000
ORDER_DATE_COLS = [
    "order_purchase_timestamp",
    "order_approved_at",
    "order_delivered_carrier_date",
    "order_delivered_customer_date",
    "order_estimated_delivery_date",
]

SQL_SAMPLE = text("SELECT order_id FROM orders ORDER BY md5(order_id) LIMIT :n")
SQL_RAW_ORDERS = text(
    "SELECT order_id, order_status, customer_id, " + ", ".join(ORDER_DATE_COLS)
    + " FROM orders WHERE order_id IN :ids"
).bindparams(bindparam("ids", expanding=True))
SQL_RAW_CUSTOMERS = text(
    "SELECT customer_id, customer_unique_id, customer_zip_code_prefix, customer_city, customer_state "
    "FROM customers WHERE customer_id IN :ids"
).bindparams(bindparam("ids", expanding=True))
SQL_RAW_ITEMS = text("""
    SELECT oi.order_id, oi.order_item_id, oi.product_id, oi.seller_id, oi.shipping_limit_date,
           oi.price, oi.freight_value,
           COALESCE(t.product_category_name_english, p.product_category_name, 'unknown') AS product_category,
           s.seller_city, s.seller_state
    FROM order_items oi
    LEFT JOIN products p ON p.product_id = oi.product_id
    LEFT JOIN product_category_name_translation t ON t.product_category_name = p.product_category_name
    LEFT JOIN sellers s ON s.seller_id = oi.seller_id
    WHERE oi.order_id IN :ids
    ORDER BY oi.order_id, oi.order_item_id
""").bindparams(bindparam("ids", expanding=True))
SQL_RAW_PAYMENTS = text(
    "SELECT order_id, payment_sequential, payment_type, payment_installments, payment_value "
    "FROM order_payments WHERE order_id IN :ids ORDER BY order_id, payment_sequential"
).bindparams(bindparam("ids", expanding=True))
SQL_RAW_REVIEWS = text(
    "SELECT order_id, review_id, review_score, review_comment_title, review_comment_message, "
    "review_creation_date, review_answer_timestamp "
    "FROM order_reviews WHERE order_id IN :ids ORDER BY order_id, review_creation_date, review_id"
).bindparams(bindparam("ids", expanding=True))


def _group_by_order(result):
    grouped = {}
    for r in result:
        row = dict(r._mapping)
        grouped.setdefault(row.pop("order_id"), []).append(row)
    return grouped


def expected_documents(pg, ids):
    """Expected documents built from raw SQL rows only (never from build_order_document)."""
    order_rows = [dict(r._mapping) for r in pg.execute(SQL_RAW_ORDERS, {"ids": ids})]
    customer_ids = list({o["customer_id"] for o in order_rows})
    customers = {
        c["customer_id"]: c
        for c in (dict(r._mapping) for r in pg.execute(SQL_RAW_CUSTOMERS, {"ids": customer_ids}))
    }
    items = _group_by_order(pg.execute(SQL_RAW_ITEMS, {"ids": ids}))
    payments = _group_by_order(pg.execute(SQL_RAW_PAYMENTS, {"ids": ids}))
    reviews = _group_by_order(pg.execute(SQL_RAW_REVIEWS, {"ids": ids}))
    expected = {}
    for o in order_rows:
        oid = o["order_id"]
        c = customers[o["customer_id"]]
        doc = {"order_status": o["order_status"]}
        for col in ORDER_DATE_COLS:
            doc[col] = o[col]
        doc["customer"] = {
            "customer_id": c["customer_id"],
            "customer_unique_id": c["customer_unique_id"],
            "zip_code_prefix": c["customer_zip_code_prefix"],
            "city": c["customer_city"],
            "state": c["customer_state"],
        }
        doc["items"] = items.get(oid, [])
        doc["payments"] = payments.get(oid, [])
        doc["reviews"] = reviews.get(oid, [])
        expected[oid] = doc
    return expected


def normalize(value):
    if isinstance(value, Decimal128):
        return value.to_decimal()
    if isinstance(value, dict):
        return {k: normalize(v) for k, v in value.items()}
    if isinstance(value, list):
        return [normalize(v) for v in value]
    return value


def first_difference(expected, actual, path=""):
    """Return a text describing the first difference, or None if equal (types included)."""
    if isinstance(expected, dict) and isinstance(actual, dict):
        for key in sorted(set(expected) | set(actual)):
            if key not in expected or key not in actual:
                return f"{path}/{key}: key missing on one side"
            found = first_difference(expected[key], actual[key], f"{path}/{key}")
            if found:
                return found
        return None
    if isinstance(expected, list) and isinstance(actual, list):
        if len(expected) != len(actual):
            return f"{path}: length {len(expected)} (SQL) vs {len(actual)} (Mongo)"
        for i, (e, a) in enumerate(zip(expected, actual)):
            found = first_difference(e, a, f"{path}[{i}]")
            if found:
                return found
        return None
    if expected != actual or type(expected) is not type(actual):
        return f"{path}: value or type differs ({type(expected).__name__} vs {type(actual).__name__})"
    return None


def test_first_difference_reports_value_type_length_and_key_changes():
    base = {"a": [{"x": Decimal("1.00")}], "b": None}
    assert first_difference(base, {"a": [{"x": Decimal("1.00")}], "b": None}) is None
    assert "/a[0]/x" in first_difference(base, {"a": [{"x": Decimal("1.01")}], "b": None})
    assert "/a[0]/x" in first_difference(base, {"a": [{"x": 1.0}], "b": None})
    assert "length" in first_difference(base, {"a": [], "b": None})
    assert "key missing" in first_difference(base, {"a": base["a"]})


def check_batch(pg, orders, ids):
    expected = expected_documents(pg, ids)
    actual = {
        d["_id"]: normalize({k: v for k, v in d.items() if k != "_id"})
        for d in orders.find({"_id": {"$in": ids}})
    }
    missing = set(ids) - actual.keys()
    assert not missing, f"{len(missing)} missing documents, first: {min(missing)}"
    for oid in ids:
        found = first_difference(expected[oid], actual[oid])
        if found:
            pytest.fail(f"Order {oid}{found}")


def test_sampled_orders_match_raw_sql_field_by_field(pg, orders):
    """Default: deterministic sample. Opt in to a bounded-memory full scan."""
    if os.getenv("OLIST_FULL_CHECK") != "1":
        ids = pg.execute(SQL_SAMPLE, {"n": SAMPLE_N}).scalars().all()
        assert len(ids) == SAMPLE_N
        check_batch(pg, orders, ids)
        return

    count = scalar(pg, "SELECT count(*) FROM orders")
    assert count > 0
    assert orders.count_documents({}) == count
    checked = 0
    query = text("SELECT order_id FROM orders ORDER BY order_id")
    with pg.execute(query.execution_options(yield_per=SAMPLE_N)) as result:
        for ids in result.scalars().partitions(SAMPLE_N):
            check_batch(pg, orders, ids)
            checked += len(ids)
    assert checked == count
    print(f"Full reconciliation: {checked} orders matched")
