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
For price, freight and payment value, reconcile exact decimal sums and counts of
non-null amounts across both paths. This catches a missing amount replaced with
zero. A mismatch fails the job. Aggregate checks cannot detect offsetting errors.
An empty reject set replaces stale quarantine. Parquet overwrites are not atomic
across tables. After interruption rerun the whole job before consuming results.

## Decisions on individual rows

- Use the primary keys in `sql/01_create_tables.sql`, including composite keys.
  Quarantine null keys and **all** copies of a duplicate key. There is no reliable
  version column to identify a winner. Repeated customer_unique_id is valid.
- Check foreign keys against accepted parents. Missing or rejected parents quarantine
  their children too. Missing ZIP coordinates and category translations are allowed.
  Products use English category, then Portuguese, then `unknown`.
- Orders require a known status and purchase and estimated timestamps. Flag as `date_order` any
  actual milestone preceding purchase or an earlier recorded milestone in the sequence
  purchase, approval, carrier, customer. Missing optional milestones are skipped.
  Estimated delivery is a forecast, so late delivery is valid. Flag canceled orders
  with a recorded customer delivery as `canceled_with_delivery`. Retain orders
  with timeline warnings and their valid children for financial reporting.
  Exclude inconsistent timelines from duration metrics or check the relevant pair.
- Reject missing or nonpositive item prices and missing or negative freight.
- Quarantine missing payment amounts, missing installment counts, missing or
  unknown payment types (use the five values from the SQL schema including
  `not_defined`), and missing review scores or scores outside 1 through 5.
- Keep delivered orders without a customer delivery timestamp, nonpositive payments
  and credit cards with fewer than one installment. Flag each condition independently.
  The counts in the handoff are observations, not hard-coded acceptance thresholds.

## Verification

CI runs `check_silver.py` in the Spark container against the one-order Bronze fixture.
It also creates a separate temporary lake with deliberately broken keys, dates,
relationships and amounts. The checks cover warning preservation and reject reasons.
These checks do not establish full-release counts or VM performance.

## Full release verification on docker-lab (2026-12-16)

Spark 4.1.4, Java 17, local[2], eight shuffle partitions, UTC. The job at
`249b45b` read a copy of the existing full Bronze release from a read-only
mount and wrote to a separate Docker volume. The default lake was unchanged.
The source database and CSV import were not rerun.

| Table | Bronze | Silver | Flagged in Silver | Quarantine |
|---|---:|---:|---:|---:|
| customers | 99,441 | 99,441 | 0 | 0 |
| sellers | 3,095 | 3,095 | 0 | 0 |
| product_category_name_translation | 71 | 71 | 0 | 0 |
| products | 32,951 | 32,951 | 0 | 0 |
| zip_code_location | 19,015 | 19,015 | 0 | 0 |
| orders | 99,441 | 99,441 | 1,396 | 0 |
| order_items | 112,650 | 112,650 | 0 | 0 |
| order_payments | 103,886 | 103,886 | 11 | 0 |
| order_reviews | 99,224 | 99,224 | 0 | 0 |
| Total | 569,774 | 569,774 | 1,407 | 0 |

The three Bronze sums matched the Parquet readback and independent CSV
totals exactly. Payments were BRL 16,008,872.12, item prices BRL 13,591,643.70
and freight BRL 2,251,909.54. The flagged counts are rows, not individual
rule violations. The run reconciles counts and totals, without checking
every field for equality.

Java logged hostname lookup errors at startup in the network-disabled container.
Spark finished all tables and stopped normally. This run is a correctness
check only. No performance conclusion is drawn from elapsed time.

## Impact on the Olist release

Under the revised policy chronology alone excludes zero payments. All 1,433 related
payments (BRL 209,487.61) remained eligible. The CSVs include
six canceled orders with recorded delivery. Warnings can overlap.

### Historical comparison with the original rejection policy

Read-only CSV analysis on 2026-12-16, before the full Spark run. These are
estimates for the former rejection rule and its downstream joins, not Spark results.
Of 99,441 orders, 1,382 (1.39%) have reversed timestamps. Carrier handoff precedes
approval in 1,359 orders, handoff precedes purchase in 166, delivery precedes
approval in 61 and delivery precedes handoff in 23. Conditions overlap.

| Table | Rows excluded by chronology or rejected order | Remaining |
|---|---:|---:|
| orders | 1,382 | 98,059 |
| order_items | 1,601 | 111,049 |
| order_payments | 1,433 | 102,453 |
| order_reviews | 1,376 | 97,848 |

The excluded payments total BRL 209,487.61 of BRL 16,008,872.12. The remaining
BRL 15,799,384.51 measures only the accepted population. Do not report it as
the full payment total. Reconcile both paths to Bronze before publishing metrics.
A rejected timeline alone does not establish that a payment was invalid.
Review this policy before building financial marts. Among the retained rows,
expect eight missing delivery flags, nine nonpositive payments and one credit
card with zero installments. The second such card payment belongs to a rejected order.

Reproduce the former impact on the source database with a read-only query.

```sql
WITH reversed AS (
    SELECT order_id FROM orders
    WHERE order_purchase_timestamp > order_approved_at
       OR order_purchase_timestamp > order_delivered_carrier_date
       OR order_purchase_timestamp > order_delivered_customer_date
       OR order_approved_at > order_delivered_carrier_date
       OR order_approved_at > order_delivered_customer_date
       OR order_delivered_carrier_date > order_delivered_customer_date
)
SELECT (SELECT count(*) FROM reversed) AS orders_affected,
       (SELECT count(*) FROM order_items JOIN reversed USING (order_id)) AS items_affected,
       (SELECT count(*) FROM order_reviews JOIN reversed USING (order_id)) AS reviews_affected,
       count(*) AS payments_affected, sum(payment_value) AS amount_affected
FROM order_payments JOIN reversed USING (order_id);
```
