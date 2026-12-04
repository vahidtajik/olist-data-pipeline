# Index experiment: find queries on the orders collection

Setup: MongoDB 8.0.38 in Docker on one VirtualBox VM (docker-lab), 99,441 documents, collection `olist.orders`. Measured with `src/olist_pipeline/mongo_explain.py`: `explain("executionStats")`, median of 5 runs of `executionTimeMillis` (server time only, caching not controlled). One VM and one data size: these numbers are an experiment, not a benchmark.

| Query | Without extra indexes | With extra indexes |
|---|---|---|
| `_id` = one order | EXPRESS_IXSCAN, 1 doc, 0 ms | same |
| `customer.customer_unique_id` (1 result) | COLLSCAN, 99,441 docs, 126 ms | IXSCAN, 1 doc, 0 ms |
| `order_status = canceled` (625 results) | COLLSCAN, 99,441 docs, 104 ms | IXSCAN, 625 docs, 2 ms |
| `order_status = delivered` (96,478 results) | COLLSCAN, 99,441 docs, 104 ms | IXSCAN, 96,478 docs, 192 ms |
| `items.product_category = garden_tools` (3,518 results) | COLLSCAN, 99,441 docs, 233 ms | IXSCAN, 3,518 docs, 9 ms |

Extra indexes: `customer.customer_unique_id`, `order_status`, `items.product_category` (single-field, created by the script).

Observations:
- Selective queries (1, 625 and 3,518 results) drop from a full scan to a handful of documents and become much faster.
- `order_status = delivered` returns about 97% of all documents. The planner still chose the index, and the query was slower than the collection scan (192 ms vs 104 ms). The cause was not investigated; a low-selectivity index does not help here.

## Aggregations (checked against PostgreSQL first)

Same setup. `src/olist_pipeline/mongo_aggregations.py` first compares each result with the PostgreSQL query, group by group (money compared as exact decimals), and only then times it. Times here are client wall time (including the Docker network and result conversion), median of 5 runs. They are not comparable with the server-side `ms` column above.

| Aggregation | Result vs PostgreSQL | Without extra indexes | With extra indexes |
|---|---|---|---|
| Monthly revenue (delivered orders, 23 months) | identical | 99,441 docs examined, 791 ms | 96,478 docs examined via the `order_status` index, 993 ms |
| Payments by type (5 groups) | identical | 99,441 docs examined, 341 ms | 99,441 docs examined, 355 ms |

Observations:
- Both aggregations return exactly the PostgreSQL results.
- The `order_status` index examined fewer documents for monthly revenue but the query was slower (993 ms vs 791 ms), the same pattern as the `delivered` find above. The cause was not investigated.
- The payments aggregation reads every document with or without indexes. The 341 vs 355 ms difference is small enough to be noise with 5 runs on one VM.