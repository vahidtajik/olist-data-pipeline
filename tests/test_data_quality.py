import os

import pytest
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

load_dotenv(override=True)


@pytest.fixture(scope="module")
def conn():
    url = URL.create(
        drivername="postgresql+psycopg",
        username=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        host=os.getenv("DB_HOST"),
        port=int(os.getenv("DB_PORT")),
        database=os.getenv("DB_NAME"),
    )
    engine = create_engine(url)
    with engine.connect() as c:
        yield c


def scalar(conn, sql):
    return conn.execute(text(sql)).scalar()


@pytest.mark.parametrize("table, expected", [
    ("customers", 99441),
    ("sellers", 3095),
    ("products", 32951),
    ("product_category_name_translation", 71),
    ("zip_code_location", 19015),
    ("orders", 99441),
    ("order_items", 112650),
    ("order_payments", 103886),
    ("order_reviews", 99224),
])
def test_row_counts(conn, table, expected):
    assert scalar(conn, f"SELECT count(*) FROM {table}") == expected


@pytest.mark.parametrize("table, col", [
    ("customers", "customer_zip_code_prefix"),
    ("sellers", "seller_zip_code_prefix"),
    ("zip_code_location", "zip_code_prefix"),
])
def test_zip_codes_are_5_digits(conn, table, col):
    bad = scalar(conn, f"SELECT count(*) FROM {table} WHERE length({col}) <> 5")
    assert bad == 0


def test_leading_zero_zip_preserved(conn):
    # 23,995 customer rows had 4-digit prefixes in the raw file
    n = scalar(conn, "SELECT count(*) FROM customers "
                     "WHERE customer_zip_code_prefix LIKE '0%'")
    assert n == 23995


def test_known_delivered_without_date(conn):
    n = scalar(conn, "SELECT count(*) FROM orders WHERE order_status = 'delivered' "
                     "AND order_delivered_customer_date IS NULL")
    assert n == 8


def test_known_canceled_with_delivery_date(conn):
    n = scalar(conn, "SELECT count(*) FROM orders WHERE order_status = 'canceled' "
                     "AND order_delivered_customer_date IS NOT NULL")
    assert n == 6


def test_null_delivery_dates(conn):
    n = scalar(conn, "SELECT count(*) FROM orders "
                     "WHERE order_delivered_customer_date IS NULL")
    assert n == 2965


def test_unique_people(conn):
    assert scalar(conn, "SELECT count(DISTINCT customer_unique_id) FROM customers") == 96096


def test_no_orphan_items(conn):
    n = scalar(conn, "SELECT count(*) FROM order_items i "
                     "LEFT JOIN orders o ON o.order_id = i.order_id "
                     "WHERE o.order_id IS NULL")
    assert n == 0


def test_money_has_no_nulls(conn):
    n = scalar(conn, "SELECT count(*) FROM order_items "
                     "WHERE price IS NULL OR freight_value IS NULL")
    assert n == 0


def test_product_columns_renamed(conn):
    n = scalar(conn, "SELECT count(*) FROM information_schema.columns "
                     "WHERE table_name = 'products' AND column_name LIKE '%lenght%'")
    assert n == 0

def test_every_order_has_a_customer(conn):
    n = scalar(conn, "SELECT count(*) FROM orders o "
                     "LEFT JOIN customers c ON c.customer_id = o.customer_id "
                     "WHERE c.customer_id IS NULL")
    assert n == 0


def test_orders_without_items_match_docs(conn):
    n = scalar(conn, "SELECT count(*) FROM orders o "
                     "WHERE NOT EXISTS (SELECT 1 FROM order_items i "
                     "WHERE i.order_id = o.order_id)")
    assert n == 775


def test_zero_weight_products(conn):
    assert scalar(conn, "SELECT count(*) FROM products "
                        "WHERE product_weight_g = 0") == 4    