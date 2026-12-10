"""Pure transform: PostgreSQL rows -> one MongoDB order document. No I/O.

Input contract (each row is a dict, e.g. dict(row._mapping)):
- order:    one row of `orders`
- customer: one row of `customers`
- items:    rows of `order_items`, each also carrying product_category_name,
            product_category_name_english, seller_city, seller_state
- payments: rows of `order_payments`
- reviews:  rows of `order_reviews`
"""
from datetime import datetime
from decimal import Decimal

from bson.decimal128 import Decimal128

ORDER_DATE_FIELDS = [
    "order_purchase_timestamp",
    "order_approved_at",
    "order_delivered_carrier_date",
    "order_delivered_customer_date",
    "order_estimated_delivery_date",
]


def _missing(v):
    # True for None, NaN and pandas NaT (all of them are != themselves, except None)
    return v is None or v != v  # noqa: PLR0124 - intentional NaN/NaT check


def _date(v):
    if _missing(v):
        return None
    return v.to_pydatetime() if hasattr(v, "to_pydatetime") else v


def _money(v):
    return None if _missing(v) else Decimal128(Decimal(str(v)))


def _int(v):
    return None if _missing(v) else int(v)


def _text(v):
    return None if _missing(v) else str(v)


def _category(item):
    # decision from docs/data_source.md: coalesce(english, portuguese, 'unknown')
    for key in ("product_category_name_english", "product_category_name"):
        if not _missing(item.get(key)):
            return item[key]
    return "unknown"


def _item(r):
    return {
        "order_item_id": _int(r["order_item_id"]),
        "product_id": r["product_id"],
        "seller_id": r["seller_id"],
        "shipping_limit_date": _date(r["shipping_limit_date"]),
        "price": _money(r["price"]),
        "freight_value": _money(r["freight_value"]),
        "product_category": _category(r),
        "seller_city": _text(r.get("seller_city")),
        "seller_state": _text(r.get("seller_state")),
    }


def _payment(r):
    return {
        "payment_sequential": _int(r["payment_sequential"]),
        "payment_type": r["payment_type"],
        "payment_installments": _int(r["payment_installments"]),
        "payment_value": _money(r["payment_value"]),
    }


def _review(r):
    return {
        "review_id": r["review_id"],
        "review_score": _int(r["review_score"]),
        "review_comment_title": _text(r["review_comment_title"]),
        "review_comment_message": _text(r["review_comment_message"]),
        "review_creation_date": _date(r["review_creation_date"]),
        "review_answer_timestamp": _date(r["review_answer_timestamp"]),
    }


def _review_key(r):
    d = _date(r["review_creation_date"])
    return (d is None, d or datetime.min, r["review_id"])


def build_order_document(order, customer, items, payments, reviews):
    doc = {"_id": order["order_id"], "order_status": order["order_status"]}
    for field in ORDER_DATE_FIELDS:
        doc[field] = _date(order[field])
    doc["customer"] = {
        "customer_id": customer["customer_id"],
        "customer_unique_id": customer["customer_unique_id"],
        "zip_code_prefix": customer["customer_zip_code_prefix"],
        "city": customer["customer_city"],
        "state": customer["customer_state"],
    }
    doc["items"] = [_item(r) for r in sorted(items, key=lambda r: r["order_item_id"])]
    doc["payments"] = [_payment(r) for r in sorted(payments, key=lambda r: r["payment_sequential"])]
    doc["reviews"] = [_review(r) for r in sorted(reviews, key=_review_key)]
    return doc