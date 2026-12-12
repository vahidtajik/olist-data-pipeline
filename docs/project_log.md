# Project Log: Olist Data Pipeline

## Phase 1 (PostgreSQL)
- Phase 1 hardening (verified on a fresh Ubuntu VM with Docker): atomic load in one transaction, locks across all 9 tables (apply_schema, load_data), one-command run: `docker compose up --build --abort-on-container-exit`
- Verified: first run 9 tables, 23 tests passed, identical query results; second run stops on both locks and keeps data intact
- Package renamed to `olist_pipeline`, DROP statements moved to `sql/00_drop.sql` (run only with `--force`), repo renamed to olist-data-pipeline

## Phase 2 (MongoDB, merged into main)
- Design docs in `docs/mongodb/`: use_case, schema_design, index_results, sql_vs_mongodb, migration_design
- MongoDB 8.0.38 as a pinned Docker service with a named volume; pymongo 4.20.2
- `mongo_transform.py` (pure function, 11 unit tests) and `migrate_to_mongo.py` (keyset batches, upsert, idempotent), 14 migration tests that compare MongoDB with PostgreSQL at run time
- Verified from scratch on the Docker VM: 99,441 orders migrated in 65.1 s, 48 tests passed (23 data quality + 11 transform + 14 migration)
- Verified second run: both PostgreSQL locks stop, the migration reports inserted=0 and modified=0 (56.2 s), 48 tests passed
- SQL vs MongoDB result (single VM, not a benchmark, see `sql_vs_mongodb.md`): MongoDB was only slightly faster for the full order by id once PostgreSQL had its missing index; PostgreSQL was faster for orders of one customer and for monthly revenue
- Open: one unexplained exit code 137 of the mongo container in an earlier run (not seen in the last two full runs)

## Phase 2 hardening (branch platform, verified from scratch on docker-lab, 2026-12-12)
- FIX-1 command-line argument validation; FIX-8 required environment variables are checked with a clear message; FIX-2 failed bulk writes are logged with operation index, order_id and error code; FIX-3 the extract is read in one REPEATABLE READ snapshot; FIX-5 a $jsonSchema validator is applied on every run; FIX-4 two measured MongoDB indexes are created by ensure_indexes.py after the migration; FIX-6 field-by-field test of 1,000 sampled orders against raw SQL; FIX-7 the SQL side of the comparison also builds the nested document (identical to MongoDB for 200 of 200 sampled orders)
- CI: GitHub Actions (ruff, tests that need no database, docker build), green on every push of branch platform so far
- Verified from scratch with `down -v` and one command, twice: exit 0, 99,441 orders migrated with failed=0 (57.6 s and 63.7 s; an earlier single run took 65.1 s before the validator), 67 tests passed. The exit code 137 of the mongo container was not seen in these runs; the cause of the earlier one is still unknown
- SQL vs MongoDB re-measured in two index states (single runs, noisy): no reliable winner for the full-order lookup once both engines are indexed; PostgreSQL was faster for monthly revenue in every session (see docs/mongodb/sql_vs_mongodb.md)
- Not done: checkpoint/resume, incremental sync, failure injection (planned as TASK-317)

## Pending
- Re-check the git history for passwords and IPs once more before the repo is made public
- Resume project section: 9 tables, ~570k rows, 67 tests, one-command Docker run; MongoDB can now be added (test count is 67 in Docker). The repo is private, so no link until it is public
- Make the repo public after phases 2 and 3 are done