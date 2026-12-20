# TASK-322 - Full batch rehearsal

From the repository root on a Linux Docker host with Compose, Python 3.11+,
Bash, gzip, OpenSSL and coreutils, place the nine original compressed files
in `data/raw/olist/` and run:

```bash
bash scripts/full_run.sh
```

Use a local Docker daemon. Allow space for image builds, both databases
and Parquet files. The input directory is read-only inside the app.
The runner validates the gzip streams, generates a new Compose project
name and disposable credentials, and ignores the checkout's .env file.
There is no host port mapping. Images and build cache can be reused.
The Spark image is built if the local tag is absent.

1. Build app and dbt and wait for both database health checks.
2. Apply the schema, load PostgreSQL, check data quality, migrate to MongoDB,
   create indexes, run tests and execute the original queries.
3. Stop the disposable MongoDB service to free memory. Run Bronze, Silver
   and staging sequentially with Spark local[2] and eight shuffle partitions.
4. Build the dbt warehouse with the pinned release assertions enabled,
   generate docs and check the four fact lineage paths.
5. Compare five report results against the original PostgreSQL tables
   using both directions of EXCEPT ALL in one repeatable-read transaction.

A successful run ends with five MATCH lines, the verification message and
`FULL_EXIT 0`. The EXIT trap removes only this project's containers, volumes,
network and project-local images. If the VM loses power, inspect the exact
project printed on the PROJECT line before cleaning up any leftovers.

## Reading the log

TIME gives whole seconds from Linux uptime for each command. RAM records
the stage, uptime, container and Docker memory usage. The sampler waits
eight seconds between docker stats calls. After each stage a separate
sample records services still running. Short jobs can finish between
samples. A timeout produces NO_SAMPLE and does not cancel the pipeline. BuildKit, the OS and filesystem cache are outside these container
figures. The total includes setup, sampling overhead and cleanup, excluding
input transfer and gzip validation. Keep the log private.

This exercises the full batch data path. Airflow retries, Kafka streaming
and the Delta experiment use separate fixtures in CI. They are not part
of the batch duration. See [VM measurements](environment.md).

## Troubleshooting

| Symptom | Check | Next action |
|---|---|---|
| Exit 2 before PROJECT | Count the original .csv.gz files and check the working copy | Restore missing inputs and verify that UID 10001 can read the files |
| No progress during setup | Check `uptime`, `free -m`, disk space and `docker compose version` on the host | Allow a slow build to finish. Investigate host load before launching another run |
| NO_SAMPLE | Look for later TIME and RAM records | Keep the gap in the report. Never replace it with zero |
| A dbt assertion fails | Read the failing test name and check the expected grain | Reproduce with the same release. Compare staging and marts before changing any expectations |
| A report differs | Identify the first missing MATCH and the SQL exception | Review both queries in sql/02_analysis.sql and sql/03_warehouse.sql. Check join grain and filters |

For a stalled run, copy the exact project name from the log into PROJECT.
These checks do not change containers.

```bash
docker compose -p "$PROJECT" --profile spark --profile dbt ps -a
docker ps --filter "label=com.docker.compose.project=$PROJECT"
```

Run these from the checkout with the same Compose settings, or use just
the second command when the disposable credentials are unavailable.
The normal exit trap cleans up after errors. Run the same entry point
again for a fresh release. The separate [order sync lab](order-sync.md)
explains when a stable source permits a checkpoint resume.
