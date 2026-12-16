import pytest
from dotenv import load_dotenv
from sqlalchemy import text

from olist_pipeline.config import pg_engine
from olist_pipeline.dataset import EXPECTED_ROWS
from olist_pipeline.run_queries import queries

load_dotenv(override=True)


@pytest.fixture(scope="module")
def conn():
    with pg_engine().connect() as conn:
        yield conn


def scalar(conn, sql):
    return conn.execute(text(sql)).scalar()


@pytest.mark.parametrize("table, expected", EXPECTED_ROWS.items())
def test_row_counts(conn, table, expected):
    assert scalar(conn, f"SELECT count(*) FROM {table}") == expected


@pytest.mark.parametrize("table, col", [
    ("customers", "customer_zip_code_prefix"),
    ("sellers", "seller_zip_code_prefix"),
    ("zip_code_location", "zip_code_prefix"),
])
def test_zip_codes_are_5_digits(conn, table, col):
    bad = scalar(conn, f"SELECT count(*) FROM {table} WHERE {col} !~ '^[0-9]{{5}}$'")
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


def test_revenue_uses_delivered_items_only(conn):
    reports = dict(queries())
    monthly, _, _, categories, _ = reports.values()
    expected = scalar(conn, """
        SELECT sum(price) FROM order_items
        WHERE order_id IN (SELECT order_id FROM orders WHERE order_status = 'delivered')
    """)
    assert scalar(conn, f"SELECT sum(revenue) FROM ({monthly}) r") == expected
    # Reconcile the complete category breakdown, before the top-ten limit.
    all_categories, separator, _ = categories.rpartition("LIMIT 10")
    assert separator, "Expected the category report to have a top-ten limit"
    assert scalar(conn, f"SELECT sum(revenue) FROM ({all_categories}) r") == expected
