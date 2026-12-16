# TASK-307 | Olist dimensional model

Approved for implementation · 2026-12-16 · PostgreSQL marts built by dbt from validated Silver staging

![Olist dimensional model with four dimensions and four facts](warehouse-erd.png)

The diagram shows selected fields. Each arrow points from one parent to zero or
more children. The complete logical relationships appear below.

## What one row means

Use separate facts for events that occur at different frequencies. Connect them through
shared dimensions and retain order_id as a business reference. For reports spanning
multiple facts, aggregate each fact to one row per order before joining. Start from
orders when the denominator includes all purchases. A direct join of items to
payments by order_id produced 117,601 rows for 112,650 items in the release.
On this release the direct inner join inflated the payment sum from
BRL 16,008,872.12 to BRL 20,308,134.71. For example, two items and three
payments on the same order produce six joined rows. Each payment appears twice.

### Order-level reconciliation

This read-only query uses the Phase 1 tables. The warehouse equivalent should
return 99,441 orders, BRL 13,591,643.70 in item prices across all statuses and
BRL 16,008,872.12 in payments. The two amounts have different definitions.

```sql
WITH items AS (
    SELECT order_id, sum(price) AS item_amount
    FROM order_items GROUP BY order_id
), paid AS (
    SELECT order_id, sum(payment_value) AS paid_amount
    FROM order_payments GROUP BY order_id
)
SELECT count(*) AS orders, sum(item_amount) AS item_total,
       sum(paid_amount) AS payment_total
FROM orders
LEFT JOIN items USING (order_id)
LEFT JOIN paid USING (order_id);
```

| Fact | Unique business key | Release rows | Columns and use |
|---|---|---:|---|
| fact_orders | order_id | 99,441 | customer_key, purchase_date_key, order_status, all five timestamps, dq_flags. Includes 775 orders with no items. |
| fact_order_items | order_id, order_item_id | 112,650 | customer_key, product_key, seller_key, purchase_date_key, shipping_limit_date, price, freight_value. One item per row, regardless of delivery status. |
| fact_payments | order_id, payment_sequential | 103,886 | customer_key, purchase_date_key, payment_type, payment_installments, payment_value, dq_flags. The source records only the order purchase time. |
| fact_reviews | order_id, review_id | 99,224 | customer_key, review_date_key, review_score, review_creation_date, review_answer_timestamp. Keep comment text in staging. |

Use exact decimal amounts. Join item rows to the unique order header for current status
when computing delivered revenue. Build header and child models from the same Silver
refresh. Require a matching header for each child. Never allocate an entire payment
to each item. No allocation model is needed for the five baseline queries.

## Dimensions and keys

- dim_customer uses customer_id at the purchase-address grain. Preserve the person's
  customer_unique_id, ZIP prefix as five characters, city and state. A person can
  have many customer records. 39 people have orders in multiple states. Group by
  customer_unique_id for repeat purchases and use the purchase address for delivery.
- dim_product uses product_id, category in Portuguese, resolved category from Silver,
  dimensions and weight. Keep the translation fallback even for missing categories.
- dim_seller uses seller_id, ZIP prefix, city and state. Coordinates can be missing
  for both sellers and customers. Enrich by left join only.
- dim_date uses one continuous calendar row per date covering all non-null event dates.
  Use YYYYMMDD integer keys, month start, year, quarter and day of week. Keep source
  timestamps without timezone for elapsed times. Derive keys from calendar dates.
- For customer, seller and product, use a deterministic SHA-256 hex surrogate of the
  UTF-8 dimension name, a colon and its non-null source identifier. PostgreSQL
  `encode(sha256(convert_to('customer:' || customer_id, 'UTF8')), 'hex')` is one
  example. Stable keys simplify full rebuilds. Test both key forms for uniqueness.
  Text keys cost more than integers. Fact uniqueness uses the source composite keys.
- Start with Type 1 corrections for the static release. A later dbt snapshot can
  track category corrections by product_id from observation time. Historical
  category values before the first snapshot cannot be inferred. Revisit Type 2
  only for an explicit as-of reporting requirement.

## Relationships

<details>
<summary>Show editable Mermaid diagram</summary>


```mermaid
erDiagram
    dim_customer ||--o{ fact_orders : address
    dim_customer ||--o{ fact_order_items : address
    dim_customer ||--o{ fact_payments : address
    dim_customer ||--o{ fact_reviews : address
    dim_product ||--o{ fact_order_items : product
    dim_seller ||--o{ fact_order_items : seller
    dim_date ||--o{ fact_orders : purchased
    dim_date ||--o{ fact_order_items : purchased
    dim_date ||--o{ fact_payments : purchased
    dim_date ||--o{ fact_reviews : reviewed
    fact_orders ||--o{ fact_order_items : order_id
    fact_orders ||--o{ fact_payments : order_id
    fact_orders ||--o{ fact_reviews : order_id
```

</details>

## Acceptance checks for TASK-309 and TASK-310

Compare grouped results with [Phase 1 SQL](../../sql/02_analysis.sql) using the same release and filters.
These are CSV reference values, pending verification against the warehouse build.

| Baseline | Definition and expected result |
|---|---|
| Monthly revenue | Delivered orders by purchase month, distinct order count and sum of price excluding freight. 96,478 orders and BRL 13,221,498.11 across months. |
| Delivery by state | 96,470 delivered orders with a recorded customer delivery. Mean seconds from purchase to delivery divided by 86,400, rounded to one decimal per state. Validate this timestamp pair independently of approval and carrier warnings. |
| Repeat buyers | All statuses, group order headers by customer_unique_id. 2,997 of 96,096 people have multiple orders (3.12%). |
| Category revenue | 110,197 delivered items. Require the all-category sum to equal monthly revenue before ranking the top ten. |
| Multiple reviews | Count order IDs with more than one review. Expect 547. |

Test required keys, uniqueness, parent relationships, status and payment-type lists,
and review bounds. Reconcile Silver totals before filtering. BRL 16,008,872.12 of
payments is a separate measure from delivered item revenue. Fail publication if
duplicate dimensions or join fan-out change counts or totals.
