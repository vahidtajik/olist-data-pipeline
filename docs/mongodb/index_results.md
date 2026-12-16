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

## FIX-4 re-measurement (docker-lab, 2026-12-11)

Same 99,441 documents, three index states. Each explain row is the median of 5 server-side runs; each state was measured once (not a benchmark).

| Query | no extra index | + idx_customer_unique_id | + idx_items_category |
|---|---|---|---|
| customer_unique_id lookup | COLLSCAN, 99,441 docs, 144 ms | IXSCAN, 1 doc, 0 ms | IXSCAN, 1 doc, 0 ms |
| items.product_category = garden_tools | COLLSCAN, 99,441 docs, 238 ms | COLLSCAN, 190 ms | IXSCAN, 3,518 docs, 10 ms |

Aggregations (client wall time, median of 5 runs). Every state examined all 99,441 documents with 0 index keys, so neither index is used by them.

| Run | monthly revenue | payments by type |
|---|---|---|
| no extra index (first run) | 1220 ms | 339 ms |
| no extra index (second run) | 683 ms | 318 ms |
| + idx_customer_unique_id | 1439 ms | 409 ms |
| + both indexes | 694 ms | 322 ms |

Reading the numbers:
- The two indexed queries change plan (COLLSCAN to IXSCAN) and examine far fewer documents. This is larger than the noise.
- Noise is large: the same plan gave 238 vs 190 ms, and the same state gave 1220 vs 683 ms. The cause of the variation was not investigated. Differences below about 2x in the aggregations are not evidence.
- The 1439 ms run cannot be blamed on idx_customer_unique_id, because the run that also had it plus the second index took 694 ms.

Decision: idx_customer_unique_id and idx_items_category are created by `ensure_indexes.py`.

Not measured: index sizes and the effect on migration write time.

idx_order_status was not re-tested here. The earlier result (the delivered query slower with it) came from single runs, and the noise above shows such differences can appear without any index change. It stays excluded as a precaution, not as an established measurement. A fair test would alternate with and without it several times.

## AUDIT-002-D | 2026-12-16 | local MongoDB 8.0.38

Isolated Windows instance, 99,441 orders. With the same filter, alternate the planner's choice and a forward natural scan. Exclude the first pair, then report medians of five server-side executionStats runs per mode. Counts matched within each pair. Zero milliseconds is below timer resolution.

| Filter | Returned | Documents examined, auto / scan | Server ms, auto / scan |
|---|---:|---:|---:|
| Customer (permanent index) | 1 | 1 / 99,441 | 0 / 138 |
| garden_tools (permanent index) | 3,518 | 3,518 / 99,441 | 13 / 272 |
| canceled (trial status index) | 625 | 625 / 99,441 | 2 / 108 |
| delivered (trial status index) | 96,478 | 96,478 / 99,441 | 205 / 109 |

The planner chose FETCH over IXSCAN for these four indexed filters. Without the trial index both status lookups used COLLSCAN. The status index saved work for rare cancellations, but it traversed 96,478 keys plus 96,478 documents for delivered orders. Keep status optional. This experiment measures finds only, not the revenue aggregation. Reported index sizes in bytes: customer 3,907,584, category 585,728, trial status 483,328. These are single-session results and do not measure write overhead.

Run `python src/olist_pipeline/mongo_explain.py --compare-scan` to compare plans without changing indexes. On a disposable Compose database only, `--create-indexes` ensures the permanent pair and creates the trial status index. `--drop-indexes` now removes only the plain ascending trial status index. Do not use it if an existing index of that name and definition must be retained.
