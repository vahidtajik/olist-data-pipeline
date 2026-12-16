"""Validate the BSON shape produced by build_order_document."""

from olist_pipeline.mongo_transform import ORDER_DATE_FIELDS

_STR = {"bsonType": "string"}
_INT = {"bsonType": ["int", "long"]}
_MONEY = {"bsonType": "decimal"}
_DATE = {"bsonType": "date"}
_DATE_OR_NULL = {"bsonType": ["date", "null"]}
_STR_OR_NULL = {"bsonType": ["string", "null"]}


def _object(fields):
    # A nullable field must still be present. Extra fields remain allowed.
    return {"bsonType": "object", "required": list(fields), "properties": fields}


def _array(fields):
    return {"bsonType": "array", "items": _object(fields)}


def order_schema():
    dates = {field: _DATE_OR_NULL for field in ORDER_DATE_FIELDS}
    dates["order_purchase_timestamp"] = _DATE
    dates["order_estimated_delivery_date"] = _DATE
    return _object({
        "_id": _STR,
        "order_status": {
            **_STR,
            "enum": ["delivered", "shipped", "canceled", "invoiced",
                     "processing", "unavailable", "approved", "created"],
        },
        **dates,
        "customer": _object({
            "customer_id": _STR,
            "customer_unique_id": _STR,
            "zip_code_prefix": {**_STR, "pattern": "^[0-9]{5}$"},
            "city": _STR,
            "state": _STR,
        }),
        "items": _array({
            "order_item_id": _INT,
            "product_id": _STR,
            "seller_id": _STR,
            "price": _MONEY,
            "freight_value": _MONEY,
            "shipping_limit_date": _DATE,
            "product_category": _STR,
            "seller_city": _STR_OR_NULL,
            "seller_state": _STR_OR_NULL,
        }),
        "payments": _array({
            "payment_sequential": _INT,
            "payment_type": {
                **_STR,
                "enum": ["credit_card", "boleto", "voucher", "debit_card", "not_defined"],
            },
            "payment_installments": _INT,
            "payment_value": _MONEY,
        }),
        "reviews": _array({
            "review_id": _STR,
            "review_score": {**_INT, "minimum": 1, "maximum": 5},
            "review_comment_title": _STR_OR_NULL,
            "review_comment_message": _STR_OR_NULL,
            "review_creation_date": _DATE,
            "review_answer_timestamp": _DATE,
        }),
    })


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