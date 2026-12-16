# ADR-008: Silver quality rules and quarantine (TASK-305)

Decision for Stage 1, branch platform.

## Storage and execution

Keep Parquet for this static full refresh. Bronze already supplies typed data from JDBC.
Check the schema before writing, including string prefixes, decimal money and timestamps
without a time zone. Reject incompatible input at job level instead of silently casting.
Delta remains a later exercise for transactional updates and version history (ADR-003).

Run after a successful Bronze reconciliation, with a single writer and no concurrent readers.
This command replaces the Silver and quarantine outputs in the selected lab lake.

```sh
docker compose --profile spark run --rm spark /opt/spark/bin/spark-submit --master 'local[2]' /opt/spark/jobs/silver.py
```

For each Bronze table, keep its original columns and add a string array `dq_flags`.
Write accepted rows to `$LAKE_URI/silver/<table>` and rejected rows, including
`reject_reasons`, to `$LAKE_URI/quarantine/<table>`. Read both back and require
input rows = accepted + quarantined. Report flagged **accepted** rows separately.
An empty reject set replaces stale quarantine. Parquet overwrites are not atomic
across tables. After interruption rerun the whole job before consuming results.

## Decisions on individual rows

- Use the primary keys in `sql/01_create_tables.sql`, including composite keys.
  Quarantine null keys and **all** copies of a duplicate key. There is no reliable
  version column to identify a winner. Repeated customer_unique_id is valid.
- Check foreign keys against accepted parents. Missing or rejected parents quarantine
  their children too. Missing ZIP coordinates and category translations are allowed.
  Products use English category, then Portuguese, then `unknown`.
- Orders require a known status and purchase and estimated timestamps. Reject any
  actual milestone preceding purchase or an earlier recorded milestone in the sequence
  purchase, approval, carrier, customer. Missing optional milestones are skipped.
  Estimated delivery is a forecast, so late delivery is valid.
- Reject missing or nonpositive item prices and missing or negative freight.
- Keep delivered orders without a customer delivery timestamp, nonpositive payments
  and credit cards with fewer than one installment. Flag each condition independently.
  The counts in the handoff are observations, not hard-coded acceptance thresholds.

## Verification

CI runs `check_silver.py` in the Spark container against the one-order Bronze fixture.
It also creates a separate temporary lake with deliberately broken keys, dates,
relationships and amounts. The checks cover warning preservation and reject reasons.
These checks do not establish full-release counts or VM performance.
