# TASK-310 | Incremental facts, product history and query parity

## Refresh contract

Run only after a successful **complete** [Silver load](staging.md). Keep that
input unchanged throughout dbt execution. A missing key means removal. Never
run these models against a single month's staging data or an incomplete feed.
A monthly backfill must first merge changes into the complete input.

All four facts use PostgreSQL delete+insert at their [business grain](warehouse.md).
The input has no reliable last-modified column. Filtering by purchase time would
miss old corrections. On each incremental run, the model computes its complete
projection and subtracts the target with EXCEPT. This compares nulls and flags
as well as amounts. Only new and changed rows are written. The transactional
post-hook removes keys absent from the corresponding staging view. This saves
writes, not scans. Staging keys must be unique and non-null. Dimensions remain
full Type 1 rebuilds. Do not read marts until the entire build succeeds.

Keep column order stable because EXCEPT matches by position. Review schema changes
and deliberately rebuild affected facts with `--full-refresh` when needed.
Each model has its own transaction. A failed build is not an atomic rollback of
all models. Rerun after correcting the cause.

## Product history

`olist_staging_history.product_history` checks the product category, translated
label and physical attributes on each observation. The version with a null
`dbt_valid_to` is current. Disappearance closes an active version. A category
correction creates a new version even if the purchase dates predate the change.
Changes between observations are not captured. Validity times refer to observation
time. The current product dimension remains Type 1. Retain the database across
runs to accumulate history.

## Reproduce

On a complete lab release, after the staging load, run from the project root:

```bash
docker compose --profile dbt build dbt
docker compose --profile dbt run --rm --no-deps dbt build --vars '{"full_release": true}'
docker compose --profile dbt run --rm --no-deps dbt build --vars '{"full_release": true}'
set -o pipefail
python3 sql/compare_queries.py --source olist_raw | docker compose exec -T db sh -c 'psql -XAt -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1'
```

Use Python 3.10+ for the comparison. Use `--source public` for a populated
Phase 1 database with the same release. In the isolated lab, `olist_raw`
contains accepted Silver rows. This comparison validates the warehouse queries
against Phase 1 SQL on those rows. It cannot independently prove Bronze or
Silver completeness.

[Original queries](../../sql/02_analysis.sql) and [warehouse queries](../../sql/03_warehouse.sql)
run in one repeatable-read transaction. The helper compares both directions
with EXCEPT ALL, ignoring result order while preserving duplicate counts.
It aborts on a mismatch and rolls back temporary results. Both top-ten queries
rank by revenue only. Ties at the cutoff can make membership ambiguous.

## Verification

[CI](https://github.com/vahidtajik/olist-data-pipeline/actions/runs/50313006069)
uses a disposable one-order database. It checks the five results against public,
verifies unchanged fact rows retain their PostgreSQL physical identifiers,
changes an old order and its item and review, adds and removes a payment and
checks that a product correction creates two versions. Those mutations are
confined to the CI fixture.

On 2026-12-18, two consecutive builds of commit `5199341` on docker-lab each
passed 89 data tests and produced nine views, four dimension tables, four
incremental facts and one snapshot. The input was the read-only TASK-305
Silver volume. All 32,951 product versions were current after the second
unchanged build. The isolated database was removed after verification.
A future isolated run starts a new history.

| Phase 1 result compared with the warehouse | Rows matched |
|---|---:|
| Monthly revenue and distinct delivered orders | 23 |
| Delivery time by customer state | 27 |
| Repeat buyers | 1 |
| Leading categories by revenue | 10 |
| Orders with multiple reviews | 1 |

There were zero differences in either direction on the full release.
The rerun preserved 96,096 people, 2,997 repeat buyers (3.12%), BRL
13,221,498.11 in delivered item revenue and 547 orders with multiple reviews.
Historical changes were simulated in CI only.
