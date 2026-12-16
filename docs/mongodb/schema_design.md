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
| `order_purchase_timestamp`, `order_estimated_delivery_date` | date | `orders` |
| `order_approved_at`, `order_delivered_*_date` | date or null | `orders` |
| `customer.*` | string | `customers` (via `orders.customer_id`) |
| `items[].order_item_id` | int | `order_items` |
| `items[].product_id`, `seller_id` | string | `order_items` |
| `items[].shipping_limit_date` | date | `order_items` |
| `items[].price`, `freight_value` | decimal (Decimal128) | `order_items` |
| `items[].product_category` | string | `coalesce(english name, Portuguese name, 'unknown')` |
| `items[].seller_city`, `seller_state` | string or null | `sellers` |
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

### Contract (AUDIT-002-C)

All keys emitted by `build_order_document` are required, including keys with a nullable value.
Additional fields are allowed. The arrays may be empty. Each entry in a nonempty array must have its full set of keys.

- Order status and payment type follow the PostgreSQL CHECK lists in `sql/01_create_tables.sql`.
- Purchase, estimated delivery, shipping limit and review timestamps are BSON dates.
  Approval and actual delivery timestamps can be null, including the known delivered orders without a delivery date.
- Customer ZIP prefixes are five ASCII digits stored as a string. Seller city and state and review comments can be null.
- Prices, freight and payments use BSON decimal. Item numbers, payment sequence and installments use BSON int or long.
  Zero installments and zero-value payments in this release are preserved.
- Review scores are integers from 1 through 5.

### Existing data

Updating the rules with `collMod` does not remove existing invalid documents. In an isolated test, the old validator accepted four examples (an empty review object, an empty payment object, an unknown status and a null purchase timestamp). All four remained after the update and none matched the new schema.
After a migration, compare `orders.count_documents({})` with `orders.count_documents({"$jsonSchema": order_schema()})`.
Matching counts establish shape and type compliance. The migration tests separately compare values with PostgreSQL.

Verified locally on 2026-12-16 with isolated PostgreSQL 17.12 and MongoDB 8.0.38:
99,441 orders inserted with zero failures, 99,441 stored documents matched the new schema.
The validator test rejected 16 invalid updates and one invalid insert with error code 121.
