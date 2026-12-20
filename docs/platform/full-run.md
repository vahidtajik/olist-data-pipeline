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
