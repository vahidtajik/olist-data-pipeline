"""MongoDB $jsonSchema validator for the orders collection (FIX-5).

Deliberately light: required keys, money as decimal, scores as integers,
and nulls allowed for optional dates and comments.
"""

from olist_pipeline.mongo_transform import ORDER_DATE_FIELDS

_STR = {"bsonType": "string"}
_INT = {"bsonType": ["int", "long"]}
_MONEY = {"bsonType": "decimal"}
_DATE_OR_NULL = {"bsonType": ["date", "null"]}
_STR_OR_NULL = {"bsonType": ["string", "null"]}


def order_schema():
    order_dates = {field: _DATE_OR_NULL for field in ORDER_DATE_FIELDS}
    return {
        "bsonType": "object",
        "required": ["_id", "order_status", "customer", "items", "payments", "reviews"],
        "properties": {
            "_id": _STR,
            "order_status": _STR,
            **order_dates,
            "customer": {
                "bsonType": "object",
                "required": ["customer_id", "customer_unique_id"],
                "properties": {"customer_id": _STR, "customer_unique_id": _STR},
            },
            "items": {
                "bsonType": "array",
                "items": {
                    "bsonType": "object",
                    "required": ["order_item_id", "product_id", "seller_id", "price", "freight_value"],
                    "properties": {
                        "order_item_id": _INT,
                        "product_id": _STR,
                        "seller_id": _STR,
                        "price": _MONEY,
                        "freight_value": _MONEY,
                        "shipping_limit_date": _DATE_OR_NULL,
                        "seller_city": _STR_OR_NULL,
                        "seller_state": _STR_OR_NULL,
                    },
                },
            },
            "payments": {
                "bsonType": "array",
                "items": {"bsonType": "object", "properties": {"payment_value": _MONEY}},
            },
            "reviews": {
                "bsonType": "array",
                "items": {
                    "bsonType": "object",
                    "properties": {
                        "review_score": _INT,
                        "review_comment_title": _STR_OR_NULL,
                        "review_comment_message": _STR_OR_NULL,
                        "review_creation_date": _DATE_OR_NULL,
                        "review_answer_timestamp": _DATE_OR_NULL,
                    },
                },
            },
        },
    }


def apply_validator(db, name="orders"):
    """Create the collection with the validator, or update it if it already exists.

    validationAction=error: an invalid document is rejected and shows up as a
    writeError in bulk_write (which write() in migrate_to_mongo logs).
    """
    validator = {"$jsonSchema": order_schema()}
    options = {"validator": validator, "validationLevel": "strict", "validationAction": "error"}
    if name in db.list_collection_names():
        db.command("collMod", name, **options)
    else:
        db.create_collection(name, **options)