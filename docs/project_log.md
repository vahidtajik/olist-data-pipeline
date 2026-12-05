# Project Log: Olist Data Pipeline

## Phase 1 (PostgreSQL)
- Phase 1 hardening (verified on a fresh Ubuntu VM with Docker): atomic load in one transaction, locks across all 9 tables (apply_schema, load_data), one-command run: `docker compose up --build --abort-on-container-exit`
- Verified: first run 9 tables, 23 tests passed, identical query results; second run stops on both locks and keeps data intact
- Package renamed to `olist_pipeline`, DROP statements moved to `sql/00_drop.sql` (run only with `--force`), repo renamed to olist-data-pipeline

## Phase 2 (MongoDB, branch `mongodb`, not merged into main yet)
- Design docs in `docs/mongodb/`: use_case, schema_design, index_results, sql_vs_mongodb, migration_design
- MongoDB 8.0.38 as a pinned Docker service with a named volume; pymongo 4.20.2
- `mongo_transform.py` (pure function, 11 unit tests) and `migrate_to_mongo.py` (keyset batches, upsert, idempotent), 14 migration tests that compare MongoDB with PostgreSQL at run time
- Verified from scratch on the Docker VM: 99,441 orders migrated in 65.1 s, 48 tests passed (23 data quality + 11 transform + 14 migration)
- Verified second run: both PostgreSQL locks stop, the migration reports inserted=0 and modified=0 (56.2 s), 48 tests passed
- SQL vs MongoDB result (single VM, not a benchmark, see `sql_vs_mongodb.md`): MongoDB was only slightly faster for the full order by id once PostgreSQL had its missing index; PostgreSQL was faster for orders of one customer and for monthly revenue
- Open: one unexplained exit code 137 of the mongo container in an earlier run (not seen in the last two full runs)

## Pending
- Update the README for the MongoDB part, then merge `mongodb` into main and re-check the git history for passwords and IPs
- Resume project section: 9 tables, ~570k rows, 48 tests, one-command Docker run; add MongoDB only after the merge. The repo is private, so no link until it is public
- Make the repo public after phases 2 and 3 are done