# SQL vs MongoDB: three read use cases

Question: is one MongoDB document per order better than the normalized PostgreSQL schema for reading orders? Short answer from these measurements: only slightly, for one use case, and only when PostgreSQL is indexed properly. It is not "MongoDB is faster".

## Environment

- PostgreSQL 17.12 and MongoDB 8.0.38 in Docker, on one VirtualBox VM (CPU and RAM not recorded). Both databases run side by side on the same VM.
- Python 3.11.18, pymongo 4.20.2, psycopg 3.3.8. Default configuration for both databases.
- Data: 99,441 orders. PostgreSQL: 7 tables (orders, order_items, order_payments, order_reviews, customers, products, sellers). MongoDB: one collection `orders` with items, payments and reviews embedded.
- Script: `src/olist_pipeline/compare_sql_mongo.py`.

## Method

- Before timing, the script checks that both engines agree: for 200 orders the number of items, payments and reviews (counts only, not field by field), for 200 customers the ordered list of order ids, and the monthly revenue result in full. All checks passed in both index states. If a check fails, nothing is timed.
- Samples are fixed (ordered by `md5` of the id). The first pass over the samples warms the caches and is not timed. The second pass is timed per call.
- Times are client wall time in milliseconds (includes the Docker network and result decoding). Single lookups: median and p95 of 200 calls. Monthly revenue: 5 runs, median and p95 of those 5.

## Use cases

1. Full order by id. PostgreSQL: one query joining 7 tables (rows multiply across items, payments and reviews). MongoDB: `find` by `_id`.
2. Orders of one customer (by `customer_unique_id`), sorted by purchase time. Both engines return only order id, status and purchase time.
3. Monthly revenue of delivered orders. PostgreSQL: join and `GROUP BY`. MongoDB: aggregation with `$dateTrunc` and `$group`. The result was identical in both.

## Index states

- State A: PostgreSQL has the primary keys and `idx_customers_unique_id` from the project schema. MongoDB has only `_id`.
- State B: state A plus PostgreSQL indexes on `orders(customer_id)`, `order_reviews(order_id)` and `customers(customer_unique_id)` (the last one duplicates an existing index), and MongoDB indexes on `customer.customer_unique_id`, `order_status` and `items.product_category`.

## Results (median / p95, ms)

| Use case | State | PostgreSQL | MongoDB |
|---|---|---|---|
| Full order by id | A | 14.08 / 33.72 | 0.50 / 0.70 |
| Full order by id | B | 0.68 / 1.60 | 0.47 / 0.65 |
| Orders of one customer | A | 14.83 / 18.59 | 82.49 / 89.30 |
| Orders of one customer | B | 0.27 / 0.41 | 0.74 / 0.97 |
| Monthly revenue | A | 379.67 / 388.64 | 696.42 / 986.78 |
| Monthly revenue | B | 429.17 / 494.90 | 770.19 / 1116.56 |

## Size (MB)

| | State A | State B |
|---|---|---|
| PostgreSQL, 7 tables including indexes | 121.5 | 138.2 |
| MongoDB `orders`: dataSize / storageSize / indexes | 108.7 / 47.9 / 4.7 | 108.7 / 47.9 / 9.4 |

These sizes are not directly comparable: the MongoDB collection contains only orders but repeats customer, category and seller data inside every document, while the PostgreSQL number covers seven tables. The gap between dataSize and storageSize was not investigated.

## Conclusion

- Full order by id: in state A MongoDB looks about 28 times faster, but most of that gap came from a missing PostgreSQL index on `order_reviews(order_id)`. With the index the gap is about 1.4 times (0.68 vs 0.47 ms median). The single document still wins this use case, by a small margin.
- Orders of one customer and monthly revenue: PostgreSQL was faster in both states (about 2.7 to 5.6 times for the customer lookup, about 1.8 times for revenue). Why was not investigated.
- The extra MongoDB indexes did not help monthly revenue (696 vs 770 ms median), and the same pattern appeared in the `explain` experiment (`index_results.md`). This was not investigated.

Limits: one VM, both databases sharing it, default configuration, one client and no concurrency, client-side timing, 200 samples for lookups and only 5 runs for revenue, and caching is only handled by a warm-up pass. This is an experiment, not a benchmark. The honest reading is that the document model removes joins for one access pattern, but costs duplicated data and a copy that needs its own ETL, and it did not beat PostgreSQL elsewhere.