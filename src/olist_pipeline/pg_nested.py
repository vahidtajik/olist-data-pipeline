"""Build the nested order document from PostgreSQL rows, exactly like the migration does."""

from sqlalchemy import text

from olist_pipeline.migrate_to_mongo import (
    SQL_CUSTOMERS,
    SQL_ITEMS,
    SQL_PAYMENTS,
    SQL_REVIEWS,
    group_by_order,
    rows,
)
from olist_pipeline.mongo_transform import build_order_document

SQL_ONE_ORDER = text("SELECT * FROM orders WHERE order_id = :oid")


def pg_nested_order(conn, oid):
    """Five queries for one order, then the same build_order_document as the migration."""
    found = rows(conn, SQL_ONE_ORDER, oid=oid)
    if not found:
        return None
    order = found[0]
    customers = {c["customer_id"]: c for c in rows(conn, SQL_CUSTOMERS, ids=[order["customer_id"]])}
    items = group_by_order(rows(conn, SQL_ITEMS, ids=[oid]))
    payments = group_by_order(rows(conn, SQL_PAYMENTS, ids=[oid]))
    reviews = group_by_order(rows(conn, SQL_REVIEWS, ids=[oid]))
    return build_order_document(
        order,
        customers[order["customer_id"]],
        items.get(oid, []),
        payments.get(oid, []),
        reviews.get(oid, []),
    )