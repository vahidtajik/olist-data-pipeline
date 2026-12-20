# TASK-319 - Delta Lake and plain Parquet

## Reproduce

From the repository root with Docker Compose v2, Bash, OpenSSL and network
access to Docker Hub and Maven Central:

```bash
bash docker/lakehouse/smoke.sh
```

The [experiment](../../spark_jobs/lakehouse.py) creates synthetic order rows
in a temporary container directory. The only host mount is the read-only job.
It never opens the existing lake, PostgreSQL or MongoDB. The CI job is
`lakehouse-smoke`. Check for four VERIFIED lines and the operation history.
Temporary tables disappear when the run ends.

The project keeps Spark 4.1.4, Java 17 and Scala 2.13. The
[Delta compatibility table](https://docs.delta.io/releases/) and
[4.3.1 Maven package for Spark 4.1](https://central.sonatype.com/artifact/io.delta/delta-spark_4.1_2.13/4.3.1)
explain the version pairing. The [Compose profile](../../docker/lakehouse/compose.yaml)
enables Delta SQL only for this experiment.

## Read the results

| Exercise | Delta | Plain Parquet baseline |
| --- | --- | --- |
| Late updates | MERGE by order ID applies newer revisions, inserts missing keys and replays the same batch twice in total. | A naive union yields five rows. Rank by revision and write the three winners to a separate path. |
| Time travel | Read version 0 and its original three columns after compaction. | Read a copy kept at a separate path by the application. |
| Schema evolution | Append four rows with an optional customer_state using per-write mergeSchema. The three earlier rows have NULL. | Files have different schemas. Enable reader-side mergeSchema to recover the combined columns. |
| Compaction | OPTIMIZE must reduce active data files while preserving all seven rows. | Explicitly coalesce to one file in a new directory and compare every row. |

The sample uses synthetic revision numbers. Olist does not supply this
sequence. A real feed needs a reliable version and a single winning change
per key per batch. The [merge](https://docs.delta.io/delta-update/) keeps
o1's newer delivered status, ignores a stale o2 and adds o3. Replaying the
same input must preserve the **data**. A log entry may still be added.

## Limits

- Delta stores Parquet data plus a transaction log. A plain directory read
  cannot identify the active Delta file set. Read it through the Delta format.
- [Version reads](https://docs.delta.io/delta-batch/) need the relevant log
  and data files. Cleanup can invalidate history. No VACUUM is run here.
- This checks one nullable additive change. Type changes, dropping columns
  and concurrent schema changes need separate migrations and tests.
- [Compaction](https://docs.delta.io/optimizations-oss/) changes file layout.
  The assertion uses active Delta files, not physical disk usage. Old files
  can remain for older versions. A single output file is a small-fixture
  choice, not a target size for a larger lake.
- This local single-writer exercise demonstrates semantics. It does not
  establish speedups, object-store concurrency or a migration of Bronze or
  Silver. The existing Parquet pipeline is unchanged.
