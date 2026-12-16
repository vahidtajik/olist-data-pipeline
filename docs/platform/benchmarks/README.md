# TASK-306 | Olist query timings on docker-lab

One exploratory session on 2026-12-16. All three engines returned the same grouped
answers for 99,441 orders, 103,886 payments (1,600,887,212 cents) and 6,939 April
2018 orders. The shortest medians here were for pandas with the input already in
memory. This is a small single-VM workload. Do not extrapolate to production.

## Warm runs

Median milliseconds across five measured runs per query, following one warm-up.
The order of queries rotates. Engine order is fixed. See [samples](samples.csv).

| Query | Spark 4.1.4 | pandas 3.1.1 | PostgreSQL 17.12 |
|---|---:|---:|---:|
| Orders by status | 774.325 | 9.224 | 28.988 |
| Payment count and sum by type | 424.528 | 12.903 | 47.939 |
| April 2018 orders by status | 363.985 | 6.760 | 16.751 |

- Ubuntu VM, two vCPUs, 7.3 GiB RAM. Spark local[2], UTC, eight shuffle partitions.
  Python 3.11.18 for pandas and the PostgreSQL client. See [environment](../environment.md).
- The timer includes submitting a query and materializing its small result on the
  client. Excludes startup, input preparation, export, result comparison and cleanup.
  Spark scans uncached Bronze Parquet with possible OS caching. pandas reads the
  projected columns into RAM first. PostgreSQL uses analyzed temporary tables with
  no indexes on a private Docker network. These are different access paths.
- Spark computes integer cents from decimals. The other engines use the exported
  integer cents. No floating point money aggregation. [Code](compare.py) checks
  every result against its warm-up and compares all groups across engines.
- [Physical plans](plans.txt) show Spark partial/final aggregation and PostgreSQL
  sequential scans followed by hash aggregation. Plans are from before execution.
  pandas uses eager groupby operations.

## Spark layout checks

The April partition predicate appears in Spark's PartitionFilters. The equivalent
timestamp range has empty PartitionFilters and pushed timestamp filters. The two
returned identical groups. Their medians were 363.985 and 617.780 ms. Reading a
timestamp column also changes scan cost, so this difference cannot be attributed
entirely to pruning.

For the full status count, two temporary unpartitioned rewrites with the same
columns produced 1 file (9,312,603 bytes, 389.437 ms) and 25 files (9,731,372 bytes,
689.395 ms). More files add opening overhead. The rewrites also differ in size
and row order. The 25-file rewrite is separate from Bronze's monthly layout.

## Timing limits

An idle one-second timer recorded 599 intervals in 600.15 seconds, maximum 1.26 s.
The same interval check under load recorded two gaps of at least three seconds
during 234.31 seconds. The 68.17 s gap was logged after Spark samples and before
pandas results. The 44.14 s gap was logged after result comparison. These are
guest timer gaps, not query times. The cause is unresolved. No sample was removed.
Treat the results as provisional until repeated on a stable host.

## Reproduce on docker-lab

Use the existing full Bronze volume and the local postgres:17 and olist-spark:4.1.4
images. From the repository root run the following on the VM.

```bash
work=$(mktemp -d)
cp docs/platform/benchmarks/{compare.py,run.sh} requirements.txt "$work/"
bash "$work/run.sh"
```

The runner mounts Bronze read-only, creates an isolated scratch volume and
temporary PostgreSQL instance and cleans up its Docker resources on exit.
No source database connection is used. Look for the grouped answers, interval
summary and exit code zero. To repeat the idle baseline, run the monitor from
[run.sh](run.sh) alone for ten minutes with no job running.
