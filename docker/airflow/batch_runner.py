"""Single-use lab bridge. Only the host invokes Docker, always with fixed argv."""

import os
import re
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

from task_metrics import TABLE, dbt_counts, measure, spark_counts

ROOT = Path(__file__).resolve().parents[2]
AF = ["docker", "compose", "-f", "docker/airflow/compose.yaml", "--profile", "airflow"]
DATA = ["docker", "compose", "-p", os.environ["BATCH_PROJECT"], "-f", "docker-compose.yml"]
SCHED = [*AF, "exec", "-T", "scheduler"]
REQUEST = re.compile(r"olist_[a-f0-9]{32}_([a-z_]+)_(20[0-9]{2}-(?:0[1-9]|1[0-2]))")
STEPS = ["bronze", "silver", "stage", "dbt_run", "snapshot", "dbt_test", "reconcile", "backfill"]


def run(args, **kwargs):
    return subprocess.run(args, cwd=ROOT, check=True, timeout=1200, **kwargs)


def sql(statement, month="2018-01", **variables):
    bindings = [arg for key, value in variables.items() for arg in ("-v", f"{key}={value}")]
    result = run([*DATA, "exec", "-T", "db", "psql", "-XAtq", "-U", "olist_ci", "-d", "olist_ci",
                  "-v", "ON_ERROR_STOP=1", "-v", "month=" + month, *bindings], input=statement, text=True,
                 stdout=subprocess.PIPE)
    return result.stdout.strip()


def execute(step, month):
    if step in ("bronze", "silver", "stage"):
        result = run([*DATA, "--profile", "spark", "run", "--rm", "--no-deps", "-T", "spark",
             "/opt/spark/bin/spark-submit", "--master", "local[2]", "--conf", "spark.ui.enabled=false",
             "--conf", "spark.sql.shuffle.partitions=2", f"/opt/spark/jobs/{step}.py"],
                     stdout=subprocess.PIPE, text=True)
        print(result.stdout, flush=True)
        return spark_counts(result.stdout)
    elif step in ("dbt_run", "snapshot", "dbt_test"):
        run([*DATA, "--profile", "dbt", "run", "--rm", "--no-deps", "-T", "dbt", step.removeprefix("dbt_")])
        return dbt_counts(sql, step)
    elif step == "reconcile":
        queries = run([sys.executable, "sql/compare_queries.py"], capture_output=True, text=True)
        report = sql(queries.stdout)
        print(report, flush=True)
        rows = [int(line.split("|")[-1]) for line in report.splitlines() if line.startswith("MATCH|")]
        if len(rows) != 5:
            raise ValueError("Expected five matched result sets")
        return sum(rows), sum(rows)
    elif step == "backfill":
        report = sql((ROOT / "sql/04_purchase_month.sql").read_text(), month)
        print(report, flush=True)
        items = sql("""SELECT count(*) FROM olist_staging_marts.fact_orders o
                       JOIN olist_staging_marts.fact_order_items i USING (order_id)
                       JOIN olist_staging_marts.dim_date d ON o.purchase_date_key=d.date_key
                       WHERE o.order_status='delivered' AND d.month_start=(:'month'||'-01')::date;""", month)
        return int(items), len(report.splitlines())
    else:
        raise ValueError("Unknown operation")


def batch(expected, month):
    run_id = "manual__olist_" + uuid4().hex
    command = [*AF, "exec", "-T", "api", "python", "/opt/airflow/verify.py", expected, month, run_id]
    seen = set()
    attempts = []
    with subprocess.Popen(command, cwd=ROOT) as verifier:
        try:
            while verifier.poll() is None:
                entries = run([*SCHED, "ls", "-1", "/tmp"], capture_output=True, text=True)
                for key in entries.stdout.splitlines():
                    match = REQUEST.fullmatch(key)
                    if not match or key in seen:
                        continue
                    step, requested = match.groups()
                    if requested != month or step not in STEPS:
                        raise RuntimeError("Unexpected request")
                    seen.add(key)
                    attempts.append(step)
                    print("Dispatch", step, month, flush=True)
                    try:
                        with measure(sql, run_id, step, attempts.count(step), month) as counts:
                            counts[:] = execute(step, month)
                    except subprocess.CalledProcessError:
                        print("OLIST ALERT failed", step, flush=True)
                        status = ".error"
                    else:
                        status = ".ok"
                    run([*SCHED, "mkdir", "/tmp/" + key + status])
                time.sleep(2)
            if verifier.returncode:
                raise RuntimeError("Airflow verification failed")
        finally:
            if verifier.poll() is None:
                verifier.terminate()
    wanted = ["bronze", "bronze"] if expected == "failed" else STEPS
    if attempts != wanted:
        raise RuntimeError(f"Unexpected dispatch sequence {attempts}")


def main():
    if not re.fullmatch(r"olist-ci-[0-9]+-[0-9]+", os.environ["BATCH_PROJECT"]):
        raise SystemExit("Requires isolated fixture project")
    if sql("select count(*), min(order_id) from public.orders;") != "1|o1":
        raise SystemExit("Expected disposable CI order")
    sql((ROOT / "sql/05_pipeline_metrics.sql").read_text())
    try:
        drill()
    finally:
        csv = sql(f"COPY (SELECT * FROM {TABLE} ORDER BY started_at) TO STDOUT WITH CSV HEADER;")
        (ROOT / "batch-metrics.csv").write_text(csv + "\n", encoding="utf8")


def drill():
    month = "2018-01"
    batch("success", month)
    check = """select purchase_month, orders, revenue::numeric(18,2) from olist_staging_marts.monthly_sales order by 1;
               select count(*) from olist_staging_history.product_history;"""
    before = sql(check)
    if before != "2018-01-01|1|10.25\n1":
        raise RuntimeError(f"Unexpected fixture result: {before}")
    sql("alter table public.orders rename to deliberately_missing;")
    try:
        batch("failed", month)
    finally:
        sql("alter table public.deliberately_missing rename to orders;")
    batch("success", month)
    if sql(check) != before:
        raise RuntimeError("Rerun changed sales or history")
    summary = sql(f"""SELECT count(*), count(DISTINCT run_id),
        count(*) FILTER (WHERE status='failed' AND task_id='bronze' AND attempt IN (1,2)),
        count(*) FILTER (WHERE status='success' AND task_id IN ('bronze','silver','stage')
                         AND rows_in=9 AND rows_out=9),
        count(*) FILTER (WHERE status='success' AND task_id='backfill' AND rows_in=1 AND rows_out=1),
        count(*) FILTER (WHERE duration_ms IS NOT NULL)
        FROM {TABLE};""")
    if summary != "18|3|2|6|2|18":
        raise RuntimeError(f"Unexpected task metrics: {summary}")
    print("VERIFIED 18 measurements across 3 runs", flush=True)
    print("VERIFIED recovery, January sales and stable product history", flush=True)


if __name__ == "__main__":
    main()
