# Migration design: PostgreSQL to MongoDB

`src/olist_pipeline/migrate_to_mongo.py` copies every order from PostgreSQL (source of truth) into the MongoDB collection `orders`, one document per order (see `schema_design.md`). The document is built by the pure function `build_order_document` in `mongo_transform.py`, which does no I/O and has its own unit tests.

## How it works

- **Keyset batches.** Orders are read in batches (default 500) with `WHERE order_id > :last ORDER BY order_id LIMIT :n`. The whole dataset is never held in memory.
- **No N+1.** Each batch costs five queries, no matter how many orders it has: orders, customers, items (joined with products, the category translation and sellers), payments, reviews. Rows are grouped by order in Python.
- **Idempotent writes.** Each order is written with `ReplaceOne({"_id": order_id}, doc, upsert=True)` in one unordered `bulk_write` per batch. Running the migration again replaces documents with identical ones.
- **Failures are counted, not hidden.** If one order fails to transform, it is logged and counted and the rest continue. Bulk write errors are counted too. The exit code is 1 if anything failed. Each failed bulk write is logged with its position in the batch, the order_id and the error code, never the document itself. This logging is unit-tested with a simulated error; a real failure was never produced, so every real run so far had `failed=0`.
- **Logging.** One line per batch (orders, inserted, modified, failed, seconds) and a final summary (extracted, transformed, inserted, modified, failed, duration, orders per second) plus the document count in MongoDB.
- **One snapshot.** The whole extract is read in one `REPEATABLE READ` transaction, set before the first query, so all batches see the same state of PostgreSQL even if it changes during the run. A test asks PostgreSQL for the isolation level; the behavior under concurrent writes was not tested.
- **Validator.** A `$jsonSchema` validator (`mongo_schema.py`, described in `schema_design.md`) is applied on every run with `validationAction: error`, so a malformed document is rejected and shows up in the bulk-write log.
- **Indexes.** `ensure_indexes.py` creates `idx_customer_unique_id` and `idx_items_category` after the migration; the measurements are in `index_results.md`.
- **Flags.** `--batch-size N`, `--limit N` (first N orders by id, for testing) and `--drop` (drops only the MongoDB collection first). Nothing in PostgreSQL is ever written or deleted. Invalid arguments stop the program before any connection: `--batch-size` and `--limit` must be at least 1, and `--drop` cannot be combined with `--limit`.

## Safety

- Without `--drop` nothing is deleted in MongoDB either, so no lock like the one in phase 1 is needed.
- `--drop` removes the collection together with its indexes and validator. The migration applies the validator again on every run, and `ensure_indexes.py` (a pipeline step) recreates the two indexes.
- Known gap: an order deleted later in PostgreSQL stays in MongoDB until the collection is dropped and rebuilt, because the migration only upserts.
- Credentials come from environment variables (`MONGO_*` and `DB_*`), never from the code or Git. A missing variable stops the program with a message that lists the names, never the values. MongoDB is not published to the host, only the app container reaches it.

## Verified runs (Docker, one VirtualBox VM, single runs, not a benchmark)

| Run | Result | Time |
|---|---|---|
| First 1,000 orders (`--limit 1000`), twice | first: 1,000 inserted; second: 0 inserted, 0 modified | 1.8 s, 1.1 s |
| Full migration into an empty MongoDB (inside `run_pipeline.py`) | 99,441 extracted, 99,441 inserted, 0 failed | 65.1 s |
| Full migration again (second pipeline run) | 99,441 extracted, 0 inserted, 0 modified, 0 failed | 56.2 s |
| From scratch with `down -v` and one command, twice, after the hardening (validator, snapshot) | 99,441 inserted, 0 failed; 67 tests passed; exit code 0 | 57.6 s and 63.7 s |
| Migration again without `--drop`, read in one REPEATABLE READ snapshot | 99,441 extracted, 0 inserted, 0 modified, 0 failed | 42.1 s |

The tests in `tests/test_mongo_migration.py` (16) compare MongoDB with PostgreSQL at run time: document and array counts, money totals, field types, empty arrays, one reference order, and a field-by-field comparison of 1,000 sampled orders (a fixed sample chosen by `md5(order_id)`) against expected documents built from raw SQL rows, without using `build_order_document`. The sample covers about 1% of the orders, and the expected values (category fallback, array order) were written from the schema design, so a misreading shared by the design and the test would not be caught.

## Pipeline order

`run_pipeline.py` runs: `apply_schema`, `load_data`, `migrate_to_mongo`, `ensure_indexes`, `pytest`, `run_queries`. The migration comes before the tests because the MongoDB tests need the data, and `ensure_indexes` comes right after it because `--drop` removes the indexes together with the collection. The full run is `docker compose up --build --abort-on-container-exit`: from scratch it ended with exit code 0 and 67 passing tests in two runs on 2026-12-12 (only the second included `ensure_indexes`).