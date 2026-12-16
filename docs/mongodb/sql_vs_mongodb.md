# SQL vs MongoDB: three read use cases

Question: is one MongoDB document per order better than the normalized PostgreSQL schema for reading orders? Short answer from these measurements: no reliable advantage for MongoDB. For the full-order lookup the order of the two engines changed between sessions once both were indexed, PostgreSQL was faster for orders of one customer, and PostgreSQL was faster for monthly revenue in every session. It is not "MongoDB is faster".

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

- Full order by id: in state A MongoDB looks far faster (about 28 times in the first session, about 16 times in the second), but most of that gap comes from missing PostgreSQL indexes (first of all on `order_reviews(order_id)`). With indexes in both engines the lookups take about 0.5 to 2 ms and the order changed between sessions (first session: MongoDB 0.47 vs PostgreSQL 0.68 ms; second session: PostgreSQL JOIN 0.56 vs MongoDB 1.21 ms). There is no reliable winner for this use case.
- Orders of one customer and monthly revenue: PostgreSQL was faster in both states (about 2.7 to 5.6 times for the customer lookup, about 1.8 times for revenue). Why was not investigated.
- The extra MongoDB indexes did not help monthly revenue (696 vs 770 ms median), and the same pattern appeared in the `explain` experiment (`index_results.md`). This was not investigated.

Limits: one VM, both databases sharing it, default configuration, one client and no concurrency, client-side timing, 200 samples for lookups and only 5 runs for revenue, and caching is only handled by a warm-up pass. This is an experiment, not a benchmark. The honest reading is that the document model removes joins for one access pattern, but costs duplicated data and a copy that needs its own ETL, and it did not beat PostgreSQL elsewhere.

## FIX-7 re-measurement (docker-lab, 2026-12-12)

Both engines were measured in two states in one session, each state once (not a benchmark). State A: no extra indexes (PostgreSQL only has `idx_customers_unique_id` from the schema; MongoDB only `_id_`). State B: PostgreSQL also has `idx_pg_orders_customer_id` and `idx_pg_reviews_order_id`; MongoDB also has `idx_customer_unique_id` and `idx_items_category`. Client wall time per call in ms, median / p95; 200 calls (5 runs for the revenue query).

The PostgreSQL side now has two variants for the full order: one JOIN query that returns flat rows, and 5 queries plus `build_order_document` that returns the same nested document as MongoDB. For all 200 sampled orders the nested document built from PostgreSQL is identical to the stored MongoDB document. Both are built by the same function, so this checks what MongoDB stored, not the transformation itself.

| Scenario | Engine | State A | State B |
|---|---|---|---|
| full order by id | PostgreSQL (one JOIN) | 12.06 / 23.78 | 0.56 / 0.79 |
| full order by id | PostgreSQL (5 queries + Python build) | 13.94 / 15.18 | 1.97 / 2.39 |
| full order by id | MongoDB (find _id) | 0.76 / 3.53 | 1.21 / 1.85 |
| orders of one customer | PostgreSQL | 15.12 / 18.26 | 0.43 / 1.53 |
| orders of one customer | MongoDB | 90.48 / 159.54 | 1.12 / 1.82 |
| monthly revenue | PostgreSQL | 541.83 / 642.88 | 532.87 / 563.85 |
| monthly revenue | MongoDB | 694.38 / 758.79 | 987.71 / 1005.59 |

Sizes: PostgreSQL (7 tables with indexes) 121.5 MB in state A and 132.7 MB in state B; MongoDB `orders` dataSize 108.7 MB, storageSize 50.7 MB, index size 4.6 MB in state A and 8.9 MB in state B.

What the numbers support:
- Indexes matter far more than the choice of engine: the PostgreSQL full-order lookup went from 12 to 0.56 ms and the customer-orders lookup from 15 to 0.43 ms; the MongoDB customer lookup went from 90 to 1.12 ms.
- Run-to-run noise is large. The MongoDB `_id` lookup (same plan in both states) took 0.76 and then 1.21 ms, and the MongoDB revenue aggregation (it uses no index) took 694 and then 988 ms. Differences of that size are not evidence.
- For the full order with indexes in both engines there is no reliable winner (JOIN 0.56, MongoDB 1.21, 5 queries 1.97 ms). An earlier session recorded in this document had the opposite order, so the order changes between sessions.
- Monthly revenue was faster in PostgreSQL in every session so far (542 vs 694 and 533 vs 988 here; 380 vs 696 and 429 vs 770 earlier). The direction was stable, the ratio was not (about 1.3x to 1.9x).

Not measured: the effect of the indexes on write and migration time. A fair comparison of the full-order lookup would alternate the states several times.

## AUDIT-002-D | 2026-12-16 | local PostgreSQL 17.12

Windows, isolated instance, nine Olist tables (569,774 rows). The benchmark fixture used the loader transformations and PostgreSQL COPY for setup, followed by ANALYZE. No ingestion times are compared. Run `python src/olist_pipeline/compare_sql_mongo.py --explain-pg` to inspect the current plans without changing the database. Each lookup uses 50 deterministic IDs, a warm-up pass, then EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON). Times are median server execution milliseconds, excluding planning and client decoding. Blocks are median root plan shared hits plus reads, not physical disk reads.

| Lookup | Scan before → after | Median ms before → after | Shared blocks before → after |
|---|---|---:|---:|
| Full order JOIN | order_reviews sequential → idx_pg_reviews_order_id | 17.8225 → 0.2240 | 1,888 → 29 |
| Customer orders | orders sequential → idx_pg_orders_customer_id | 28.7795 → 0.0530 | 1,860 → 8 |

Both sets of 50 results matched across states, comparing all rows. A repeat using the CLI plan helper gave 19.2480 → 0.2405 ms and 30.8100 → 0.0495 ms, respectively, with the same block counts. The two indexes took 5,857,280 and 5,898,240 bytes, respectively. They were built in a transaction in the isolated benchmark and rolled back. They remain opt-in for the lookup benchmark. This does not establish a benefit to every batch workload or justify changing the default ingestion schema.

The client timing tool now refuses to time mismatched nested orders, and uses nearest-rank p95 (observation 190 of 200). Older tables used observation 191. For five revenue runs p95 is the maximum. Avoid interpreting these tails as production latency.

## AUDIT-002-E | Full read-model reconciliation

The default integration test compares 1,000 deterministic orders. For a release check, pause source and target writes, ensure the lab databases are running with the migration complete and the app image is current, then run:

```bash
docker compose run --rm --no-deps -e OLIST_FULL_CHECK=1 app python -m pytest tests/test_mongo_migration.py -q -s
```

The optional mode checks equal nonzero counts, streams PostgreSQL IDs in batches of 1,000 and fetches matching MongoDB documents by ID. Expected values are assembled from SQL independently of the migration transform. The comparison checks fields, types after Decimal128 normalization, array lengths and ordering. The PostgreSQL tests share a REPEATABLE READ snapshot. MongoDB is read in separate queries, so there is no cross-database snapshot.

On 2026-12-16 an isolated Windows run with PostgreSQL 17.12 and MongoDB 8.0.38 matched all 99,441 orders. A separate one-document negative control changed only the customer city in a scratch collection. The comparison reported the correct path without printing either field value. These checks cover the static Olist read model, not continuous sync.
