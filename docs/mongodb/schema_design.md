# Schema design: one MongoDB document per order

This document describes the shape of one order document. The sample below is a real order from the Olist data (`order_id` 0008288a...): two identical items, one payment, one review.

## Sample document (MongoDB extended JSON)

```json
{
  "_id": "0008288aa423d2a3f00fcb17cd7d8719",
  "order_status": "delivered",
  "order_purchase_timestamp": {"$date": "2018-02-13T22:10:21Z"},
  "order_approved_at": {"$date": "2018-02-15T03:55:52Z"},
  "order_delivered_carrier_date": {"$date": "2018-02-20T18:23:28Z"},
  "order_delivered_customer_date": {"$date": "2018-02-26T13:55:22Z"},
  "order_estimated_delivery_date": {"$date": "2018-03-06T00:00:00Z"},
  "customer": {
    "customer_id": "2355af7c75e7c98b43a87b2a7f210dc5",
    "customer_unique_id": "9e4159995424971423b98c4a8bc11529",
    "zip_code_prefix": "06600",
    "city": "jandira",
    "state": "SP"
  },
  "items": [
    {
      "order_item_id": 1,
      "product_id": "368c6c730842d78016ad823897a372db",
      "seller_id": "1f50f920176fa81dab994f9023523100",
      "shipping_limit_date": {"$date": "2018-02-21T02:55:52Z"},
      "price": {"$numberDecimal": "49.90"},
      "freight_value": {"$numberDecimal": "13.37"},
      "product_category": "garden_tools",
      "seller_city": "sao jose do rio preto",
      "seller_state": "SP"
    },
    {
      "order_item_id": 2,
      "product_id": "368c6c730842d78016ad823897a372db",
      "seller_id": "1f50f920176fa81dab994f9023523100",
      "shipping_limit_date": {"$date": "2018-02-21T02:55:52Z"},
      "price": {"$numberDecimal": "49.90"},
      "freight_value": {"$numberDecimal": "13.37"},
      "product_category": "garden_tools",
      "seller_city": "sao jose do rio preto",
      "seller_state": "SP"
    }
  ],
  "payments": [
    {
      "payment_sequential": 1,
      "payment_type": "boleto",
      "payment_installments": 1,
      "payment_value": {"$numberDecimal": "126.54"}
    }
  ],
  "reviews": [
    {
      "review_id": "5505c1cce299b1e0b3f8e4b428417362",
      "review_score": 5,
      "review_comment_title": null,
      "review_comment_message": null,
      "review_creation_date": {"$date": "2018-02-27T00:00:00Z"},
      "review_answer_timestamp": {"$date": "2018-03-02T10:20:40Z"}
    }
  ]
}
```

## Fields and types

| Field | BSON type | Source |
|---|---|---|
| `_id` | string | `orders.order_id` |
| `order_status` | string | `orders.order_status` |
| `order_*_timestamp`, `order_approved_at`, `order_delivered_*_date`, `order_estimated_delivery_date` | date or null | `orders` |
| `customer.*` | string | `customers` (via `orders.customer_id`) |
| `items[].order_item_id` | int | `order_items` |
| `items[].product_id`, `seller_id` | string | `order_items` |
| `items[].shipping_limit_date` | date | `order_items` |
| `items[].price`, `freight_value` | decimal (Decimal128) | `order_items` |
| `items[].product_category` | string | `coalesce(english name, Portuguese name, 'unknown')` |
| `items[].seller_city`, `seller_state` | string | `sellers` |
| `payments[].payment_sequential`, `payment_installments` | int | `order_payments` |
| `payments[].payment_type` | string | `order_payments` |
| `payments[].payment_value` | decimal (Decimal128) | `order_payments` |
| `reviews[].review_id` | string | `order_reviews` |
| `reviews[].review_score` | int | `order_reviews` |
| `reviews[].review_comment_title`, `review_comment_message` | string or null | `order_reviews` |
| `reviews[].review_creation_date`, `review_answer_timestamp` | date | `order_reviews` |

Not copied on purpose: geolocation, product dimensions and weight (not needed for order lookups).

## Conventions

- **Dates:** BSON Date. The source timestamps have no time zone, so they are stored as given and treated as UTC, without conversion. Missing values (NaT in pandas) become `null`.
- **Money:** Decimal128, never float, so the values keep the exact `NUMERIC(10,2)` precision of PostgreSQL.
- **Zip codes:** strings of 5 characters, so leading zeros survive.
- **Empty arrays:** `items`, `payments` and `reviews` are always present. An order without rows gets `[]`, never a missing key.
- **Missing optional values:** the key stays and the value is `null`, so every document has the same shape.
- **Order inside arrays:** items by `order_item_id`, payments by `payment_sequential`, reviews by `review_creation_date` then `review_id`. A fixed order makes re-runs and tests deterministic.
- **Snapshot:** product and seller data are copied at ETL time (see `use_case.md`, Limitations).

## Validation

A `$jsonSchema` validator is applied by `migrate_to_mongo.py` on every run (`src/olist_pipeline/mongo_schema.py`): `create_collection` when the collection is new, `collMod` when it already exists. It uses `validationAction: error`, so an invalid document is rejected and appears as a write error in the migration log.

It checks:
- required keys: `_id`, `order_status`, `customer` (with `customer_id`, `customer_unique_id`), `items`, `payments`, `reviews`;
- money (`price`, `freight_value`, `payment_value`) is `decimal`, never float;
- `order_item_id` and `review_score` are integers;
- optional order dates, item and review dates, seller city and state, and review comments may be `null`.

It deliberately does not check allowed values (for example the set of order statuses), string lengths or zip-code format: PostgreSQL already enforces those, and a stricter schema risks rejecting real documents.

Verified on docker-lab on 2026-12-12: a full migration with `--drop` inserted 99,441 documents with `failed=0` while the validator was active, and a test on a temporary collection checks that a float price and a missing `items` key are rejected.

Limit (from MongoDB's documented behavior, not tested here): changing the validator with `collMod` applies to later inserts and updates; documents already in the collection are not re-checked.
```