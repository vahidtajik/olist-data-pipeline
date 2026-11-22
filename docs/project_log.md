# Project Log: Olist Data Pipeline

- Phase 1 hardening (verified on a fresh Ubuntu VM with Docker): atomic load in one transaction, locks across all 9 tables (apply_schema, load_data), one-command run: `docker compose up --build --abort-on-container-exit`
- Verified: first run 9 tables, 23 tests passed, identical query results; second run stops on both locks and keeps data intact

## Pending before sending the resume
- Rename repo to olist-data-pipeline and update the remote URL
- Write the resume project section (9 tables, ~570k rows, 23 tests, one-command Docker run)