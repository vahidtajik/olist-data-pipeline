# Migration design: PostgreSQL to MongoDB

`src/olist_pipeline/migrate_to_mongo.py` copies every order from PostgreSQL (source of truth) into the MongoDB collection `orders`, one document per order (see `schema_design.md`). The document is built by the pure function `build_order_document` in `mongo_transform.py`, which does no I/O and has its own unit tests.

## How it works

- **Keyset batches.** Orders are read in batches (default 500) with `WHERE order_id > :last ORDER BY order_id LIMIT :n`. The whole dataset is never held in memory.
- **No N+1.** Each batch costs five queries, no matter how many orders it has: orders, customers, items (joined with products, the category translation and sellers), payments, reviews. Rows are grouped by order in Python.
- **Idempotent writes.** Each order is written with `ReplaceOne({"_id": order_id}, doc, upsert=True)` in one unordered `bulk_write` per batch. Running the migration again replaces documents with identical ones.
- **Failures are counted, not hidden.** If one order fails to transform, it is logged and counted and the rest continue. Bulk write errors are counted too. The exit code is 1 if anything failed. (This failure path has not been exercised in a real run: every run so far had `failed=0`.)
- **Logging.** One line per batch (orders, inserted, modified, failed, seconds) and a final summary (extracted, transformed, inserted, modified, failed, duration, orders per second) plus the document count in MongoDB.
- **Flags.** `--batch-size N`, `--limit N` (first N orders by id, for testing) and `--drop` (drops only the MongoDB collection first). Nothing in PostgreSQL is ever written or deleted.

## Safety

- Without `--drop` nothing is deleted in MongoDB either, so no lock like the one in phase 1 is needed.
- Known gap: an order deleted later in PostgreSQL stays in MongoDB until the collection is dropped and rebuilt, because the migration only upserts.
- Credentials come from environment variables (`MONGO_*` and `DB_*`), never from the code or Git. MongoDB is not published to the host, only the app container reaches it.

## Verified runs (Docker, one VirtualBox VM, single runs, not a benchmark)

| Run | Result | Time |
|---|---|---|
| First 1,000 orders (`--limit 1000`), twice | first: 1,000 inserted; second: 0 inserted, 0 modified | 1.8 s, 1.1 s |
| Full migration into an empty MongoDB (inside `run_pipeline.py`) | 99,441 extracted, 99,441 inserted, 0 failed | 65.1 s |
| Full migration again (second pipeline run) | 99,441 extracted, 0 inserted, 0 modified, 0 failed | 56.2 s |

The tests in `tests/test_mongo_migration.py` (14) compare MongoDB with PostgreSQL at run time: document and array counts, money totals, field types, empty arrays and one reference order. Field by field comparison is done for that one order only.

## Pipeline order

`run_pipeline.py` runs: `apply_schema`, `load_data`, `migrate_to_mongo`, `pytest`, `run_queries`. The migration comes before the tests because the MongoDB tests need the data. The full run is `docker compose up --build --abort-on-container-exit`: 48 tests passed from scratch and on the second run.