# Olist ERD Design

| Table | Primary key | Foreign keys |
|---|---|---|
| customers | customer_id | none |
| sellers | seller_id | none |
| products | product_id | none |
| orders | order_id | customer_id -> customers |
| order_items | (order_id, order_item_id) | order_id -> orders; product_id -> products; seller_id -> sellers |
| order_payments | (order_id, payment_sequential) | order_id -> orders |
| order_reviews | (review_id, order_id) | order_id -> orders |
| product_category_name_translation | product_category_name | none |
| zip_code_location | zip_code_prefix | none |

## Relationships
- orders -> order_items / order_payments / order_reviews: one to zero-or-many (use LEFT JOIN).
- customers -> orders: one to one at customer_id level, one to many at customer_unique_id level.

## Deliberately no foreign key
- products.product_category_name -> translation: 2 categories have no translation.
- customers/sellers zip prefix -> zip_code_location: 157 customer and 7 seller prefixes are missing; the raw geolocation prefix is not unique, so it is aggregated to one row per prefix in the ETL.