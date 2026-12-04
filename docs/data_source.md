# Olist Dataset - Data Notes

## Source
Brazilian E-Commerce Public Dataset by Olist (9 CSV files, stored as .csv.gz in data/raw/olist/).
License: Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International (CC BY-NC-SA 4.0).
License text: https://creativecommons.org/licenses/by-nc-sa/4.0/
Usage: non-commercial portfolio/learning project. Raw data is not redistributed in this repository (excluded via .gitignore).

## orders (olist_orders_dataset)
- Rows: 99,441 | Columns: 8
- Primary key: order_id (0 duplicates)
- Timestamp columns are strings; convert to TIMESTAMP in ETL.
- Nullable: order_approved_at (160), order_delivered_carrier_date (1,783), order_delivered_customer_date (2,965)
- Statuses: delivered, shipped, canceled, unavailable, invoiced, processing, created, approved
- Known inconsistencies (kept as-is): 8 delivered orders without customer delivery date; 6 canceled orders with a customer delivery date.

## customers (olist_customers_dataset)
- Rows: 99,441 | Columns: 5 | Nulls: none
- Primary key: customer_id (0 duplicates); one customer_id per order.
- customer_unique_id identifies the real person: 96,096 unique values; 2,997 people ordered more than once.
- customer_zip_code_prefix is read as int64; leading zeros are lost (verified): min is 1003, and 23,995 rows (about 24%) have 4-digit prefixes. Plan: VARCHAR(5), read with dtype=str and zero-pad to 5 digits in ETL.

## sellers (olist_sellers_dataset)
- Rows: 3,095 | Columns: 4 | Nulls: none
- Primary key: seller_id (0 duplicates).
- seller_zip_code_prefix is read as int64; leading zeros are lost (verified): min is 1001, and 1,027 rows (about 33%) have 4-digit prefixes. Plan: VARCHAR(5), read with dtype=str and zero-pad to 5 digits in ETL.

## products (olist_products_dataset)
- Rows: 32,951 | Columns: 9
- Primary key: product_id (0 duplicates).
- Nulls: 610 in product_category_name, product_name_lenght, product_description_lenght, product_photos_qty; 2 in weight/length/height/width.
- Verified: the 610 nulls co-occur in the same rows across the 4 metadata columns; the 2 nulls co-occur across the 4 weight/dimension columns. Keep as NULL in ETL.
- Source typo: product_name_lenght / product_description_lenght. Plan: rename to *_length in ETL.
- Numeric columns read as float64 because of NaN; plan: INTEGER in PostgreSQL, nullable Int64 in pandas.
- product_category_name is Portuguese; joins to product_category_name_translation.
- Numeric types verified: no fractional values in the 7 numeric columns, so INTEGER is safe. Anomaly: 4 products have product_weight_g = 0 (source data error, kept as-is; do not add CHECK weight > 0). No product has a zero length/height/width.

## product_category_name_translation
- Rows: 71 | Columns: 2 | Nulls: none
- Primary key: product_category_name (0 duplicates); maps Portuguese to English category names.
- Coverage: products has 73 distinct categories; 2 have no translation (pc_gamer, portateis_cozinha_e_preparadores_de_alimentos). No unused translations.
- Impact: use LEFT JOIN from products; no foreign key to this table. Handling of the 2 missing translations: use coalesce(english name, Portuguese name, 'unknown').

## order_items (olist_order_items_dataset)
- Rows: 112,650 | Columns: 7 | Nulls: none
- Primary key (verified): (order_id, order_item_id), 0 duplicates. One order can have up to 21 items.
- 98,666 of 99,441 orders have at least one item; 775 orders have no items: unavailable 603, canceled 164, created 5, invoiced 2, shipped 1. The 3 invoiced/shipped orders without items are source inconsistencies (kept as-is). Use LEFT JOIN from orders.
- shipping_limit_date is a string; convert to TIMESTAMP in ETL.
- price and freight_value read as float64; plan: NUMERIC(10,2) in PostgreSQL.


## order_payments (olist_order_payments_dataset)
- Rows: 103,886 | Columns: 5 | Nulls: none
- Primary key (verified): (order_id, payment_sequential), 0 duplicates.
- 99,440 of 99,441 orders have a payment; the 1 without (bfbd0f9bdef84302105ad712db648a6c) is status delivered, a source inconsistency (kept as-is).
- payment_type: credit_card 76,795; boleto 19,784; voucher 5,775; debit_card 1,529; not_defined 3.
- Anomalies (kept as-is): 9 rows with payment_value = 0 (6 voucher, 3 not_defined). The 3 not_defined rows belong to canceled orders (payment never completed). 2 credit_card rows (payment_sequential 2) have payment_installments = 0 with non-zero value, a source data error; do not add CHECK (payment_installments >= 1).
- payment_value read as float64; plan: NUMERIC(10,2) in PostgreSQL.

## order_reviews (olist_order_reviews_dataset)
- Rows: 99,224 | Columns: 7
- Primary key (verified): (review_id, order_id), 0 duplicates. review_id alone repeats (814 repeated rows): one review_id can link to several orders.
- 98,673 of 99,441 orders have a review; 768 have none. Some orders have more than one review (99,224 rows vs 98,673 orders). Use LEFT JOIN from orders.
- review_score values: only 1 to 5 (1: 11,424; 2: 3,151; 3: 8,179; 4: 19,142; 5: 57,328).
- Nulls: review_comment_title 87,656; review_comment_message 58,247; all other columns complete. Both text columns are nullable by design (score-only reviews).
- review_creation_date and review_answer_timestamp are strings; convert to TIMESTAMP in ETL.
- review_comment_message may contain newlines/commas; mind CSV quoting when bulk loading.

## geolocation (olist_geolocation_dataset)
- Rows: 1,000,163 | Columns: 5 | Nulls: none
- No natural key: geolocation_zip_code_prefix repeats heavily (981,148 repeated rows). 19,015 distinct prefixes (verified).
- geolocation_zip_code_prefix read as int64; leading zeros are lost (verified): min is 1001, and 245,733 rows (about 24%) have 4-digit prefixes. Plan: VARCHAR(5), read with dtype=str and zero-pad to 5 digits in ETL.
- Impact: do not JOIN directly to customers/sellers (row explosion) and no foreign key. Plan: aggregate to one row per zip prefix in ETL (design decision for the ERD stage).
- Coverage (verified): 157 distinct customer zip prefixes and 7 distinct seller zip prefixes are missing from geolocation. Therefore no foreign key from customers/sellers to the location table; join logically with LEFT JOIN.
- City/state consistency (verified): 8,556 of 19,015 prefixes have more than one city spelling (e.g. prefix 01046: "sao paulo" 125 rows vs "são paulo" 16 rows); 8 prefixes have more than one state. Decision: zip_code_location keeps only aggregated coordinates; city/state come from customers/sellers.