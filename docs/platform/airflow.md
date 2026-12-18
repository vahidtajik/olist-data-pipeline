# TASK-311 - Airflow lab

The test proves that Airflow can schedule and execute one task. It has no
connection to Olist data. Spark and dbt orchestration belongs to TASK-312.

## Run a disposable check

From the repository root on Linux with Docker Compose v2, Bash and OpenSSL:

```bash
bash docker/airflow/smoke.sh
```

The script builds a dedicated runtime, migrates a fresh PostgreSQL 17 metadata
database, checks LocalExecutor and authenticates to the Airflow API. It waits
for DAG discovery, triggers a unique run and checks both the run and the
individual task. Look for `VERIFIED olist_hello hello success` followed by
`AIRFLOW finished code=0`. The script removes its random Compose project,
including its metadata and log volumes. Cached base images may remain.
After a forced VM shutdown, inspect `docker compose ls -a` for an interrupted
test before starting another one.

## Optional interactive lab

Use a dedicated checkout. From the repository root, create a private environment
file once. Keep the same values across restarts of this metadata database.

```bash
cd docker/airflow
(
  set -euC
  umask 077
  {
    echo "AF_DB_PASSWORD=$(openssl rand -hex 24)"
    echo "AF_JWT_SECRET=$(openssl rand -hex 32)"
    echo "AF_ADMIN_PASSWORD=$(openssl rand -hex 24)"
    echo "AF_FERNET_KEY=$(openssl rand -base64 32 | tr '+/' '-_')"
  } > .env
)
```

If the file exists, check it privately before continuing. Never paste its
contents into logs. Start the services from the same directory:

```bash
docker compose -p olist-airflow --profile airflow build init
docker compose -p olist-airflow --profile airflow up -d api processor scheduler
docker compose -p olist-airflow --profile airflow ps -a
```

An exit code of zero for the one-time migration service is expected.
For a remote VM, forward port 8080 from the workstation with
`ssh -N -L 8080:127.0.0.1:8080 vboxuser@192.168.100.24`.
Open http://127.0.0.1:8080 and use account `olist` with the local
`AF_ADMIN_PASSWORD`. Trigger `olist_hello` manually. Rebuild the image
after changing DAG files. Stop the stack while preserving its data with
`docker compose -p olist-airflow --profile airflow down`.

## Evidence

[CI run 50315839527](https://github.com/vahidtajik/olist-data-pipeline/actions/runs/50315839527)
verified LocalExecutor and a successful hello task. See [ADR-005](adr/005-airflow.md)
for the choice of executor and [environment](environment.md) for resource notes.
