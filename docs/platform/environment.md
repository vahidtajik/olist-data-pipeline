# Data Platform environment (TASK-300)

Measurements are from 2026-12-10 unless dated separately.
Items marked "not measured" were not checked yet.

## Machines

| Machine | Role in the Data Platform | RAM | vCPU | Swap | Disk |
|---|---|---|---|---|---|
| Windows host | VS Code, Git Bash, Python 3.11 venv | 16,267 MB | 4 logical (physical cores not measured) | n/a | n/a |
| docker-lab (Ubuntu) | main Data Platform machine | 7.3 GiB visible to the OS | 2 | none | 40 GB partition, 9.3 GB used, 28 GB free |
| master (Debian 13) | holds the real `digikala_db`; powered off during heavy runs | not re-measured after resize | not re-measured | not re-measured | 4.2 GiB free (before this task) |
| slave (Debian 13) | fallback / optional second node | 7.8 GiB (earlier measurement) | 2 | 2.0 GiB | 20 GiB free |

Decisions so far:
- The Data Platform reads from the Docker Postgres on docker-lab, not from the real database on master.
- Disk resize: not needed now (docker-lab has a plain 40 GB partition, no LVM). Revisit if free space drops below 10 GiB.
- Swap: none on docker-lab on purpose, so out-of-memory shows up as exit code 137 instead of being hidden.
- vCPU stays at 2 until the Windows physical core count is known.

## Versions (docker-lab)

- Docker Engine 29.9.3 (build 5457199)
- Docker Compose v5.7.1

## Baseline: Phase 2 stack (db + mongo, data loaded)

`docker system df` before the baseline: images 5 (2.668 GB), containers 3, local volumes 4 (646.9 MB), build cache 1.358 GB.

`docker stats --no-stream` (single readings, not a benchmark):

| Moment | db (postgres:17) | mongo (8.0.38) |
|---|---|---|
| 20 s after start, idle | 77.9 MiB | 433.9 MiB |
| after the 48 tests | 159.9 MiB | 552.2 MiB |

`free -h` right after start: 739 MiB used, 6.5 GiB available.
Phase 2 tests on the resized VM: 48 passed in 19.57 s.

## Compose profile layout (proposal, nothing built yet)

`core` (db, mongo, app), `lake` (minio), `spark`, `dbt`, `airflow`, `kafka`.
Rule: `core` plus at most one or two heavy profiles at a time.
Memory is measured with `docker stats --no-stream` after each stage and added here.

## Image pull plan (pulls from Iran are flaky)

1. Pull one heavy image at a time; on `connection reset` or `DeadlineExceeded`, retry.
2. If pulls keep failing: pull on a machine with a stable connection, `docker save -o image.tar <image>`, copy with `scp`, then `docker load -i image.tar` on docker-lab.
3. After each pull, record the image tag, digest and size here.
4. No real secrets on docker-lab (the mirrors in `daemon.json` are unverified).

## Known issues

- On the Windows host, the variables `DB_PASSWORD`, `DB_PORT`, `DB_USER`, `DB_HOST` and `DB_NAME` are already defined in terminals and their source was not found (not in Windows environment variables, `.bashrc`, `.profile` or `.vscode`; the VS Code Python extension is an unverified guess). Fixed in effect by `load_dotenv(override=True)` in all scripts and tests (verified: 34 passed, 14 skipped on Windows with a wrong `DB_PASSWORD` set; 48 passed in Docker). The source of the variables is still unknown.

## Airflow smoke test (2026-12-18)

[GitHub Actions](https://github.com/vahidtajik/olist-data-pipeline/actions/runs/50315839527)
reported 308.4 MiB for the API, 273.4 MiB for the scheduler, 191.8 MiB for
the DAG processor and 50.83 MiB for metadata PostgreSQL. These are point
samples from Docker stats after hello completed on a 7.746 GiB runner.
The migration container had exited. Measure the VM separately before
planning concurrent Spark and Airflow jobs.

## Kafka on GitHub Actions (2026-12-20)

The [Kafka job](https://github.com/vahidtajik/olist-data-pipeline/actions/runs/50613486472)
reported apache/kafka:4.4.0 at `sha256:833b867a9585a141da455dc2b57431c65cbccb27f11c91f694444cca9f777e0f`.
Docker image inspect reported 240139174 bytes. The running broker used
332.3 MiB of 7.745 GiB in one sample after replay. This does not measure
peak usage, download size or capacity on docker-lab.

## Full batch rehearsal

On 2026-12-20, [the runner at d4889be](https://github.com/vahidtajik/olist-data-pipeline/blob/d4889be5dba9a612ab096300468cbd5492e37deb/scripts/full_run.sh)
completed the pinned release on docker-lab in **1,023 seconds (17 min 03 s)**.
The VM had two vCPUs, 7,424 MiB RAM, no swap and 15 GiB free on the root
filesystem. The databases and lake started empty. Docker could reuse cached
layers and the Spark image. This is one successful run, not a cold-image benchmark.

| Stage | Seconds | Samples during stage | Largest sampled sum (MiB) | After stage (MiB) |
|---|---:|---:|---:|---:|
| Build and start services | 120 | 1 | 362.0 | 119.9 |
| PostgreSQL load, checks and MongoDB | 292 | 22 | 917.8 | 420.1 |
| Bronze | 129 | 9 | 965.8 | 159.7 |
| Silver | 156 | 14 | 1,392.8 | 159.9 |
| Stage in PostgreSQL | 102 | 9 | 916.7 | 162.8 |
| dbt build, docs and lineage | 84 | 6 | 609.5 | unavailable |
| Five SQL comparisons | 4 | 0 | unavailable | 297.9 |

The commands account for 887 seconds. The remaining 136 seconds include
between-stage sampling, stopping MongoDB and cleanup. Each sample sums
the project containers reported together by Docker stats. The largest
observed sum is a lower bound on peak usage. BuildKit and host memory
are outside these sums. Some sampling calls returned no data during setup,
Bronze and after dbt. The last comparison finished before the first poll.

### Validation

- PostgreSQL quality checks passed (24), followed by 94 tests after migration.
  MongoDB received 99,441 orders in 71.7 seconds with zero failed writes.
- Bronze, Silver and staging each reported 569,774 rows in and out.
- dbt passed all 108 build nodes, including 90 data tests. Four fact paths
  passed the manifest check.
- Monthly (23 rows), delivery (27), repeat buyers (1), categories (10) and
  reviews (1) matched in both directions, including duplicate multiplicities.
- Both the runner and SSH returned zero after cleanup.

An earlier attempt stopped after setup because the script treated a missing
stats sample as a failed stage. A separate preflight hit a 60-second Docker
information timeout. The successful run omitted that extra probe and logged
missing samples separately. The root cause of the slow Docker responses
was not established. See the [runbook](full-run.md) for reproduction.
