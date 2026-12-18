"""Manual full refresh followed by one purchase-month reporting backfill."""

import logging
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from airflow.sdk import dag, get_current_context, task


@dag(
    dag_id="olist_batch",
    schedule=None,
    start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
    catchup=False,
    max_active_runs=1,
    is_paused_upon_creation=False,
    tags=["olist", "batch"],
)
def olist_batch():
    @task(retries=1, retry_delay=timedelta(seconds=10), execution_timeout=timedelta(minutes=25))
    def dispatch(step):
        context = get_current_context()
        month = context["dag_run"].conf.get("month", "")
        if not isinstance(month, str) or not re.fullmatch(r"20[0-9]{2}-(0[1-9]|1[0-2])", month):
            raise ValueError("Supply a purchase month as YYYY-MM")
        key = f"olist_{uuid4().hex}_{step}_{month}"
        root = Path("/tmp")
        request = root / key
        logging.info("Request %s for %s, run %s", step, month, context["run_id"])
        request.mkdir()
        try:
            deadline = time.monotonic() + 1440
            while time.monotonic() < deadline:
                if (root / (key + ".ok")).is_dir():
                    return step
                if (root / (key + ".error")).is_dir():
                    break
                time.sleep(2)
            logging.error("OLIST ALERT step=%s run=%s failed or timed out", step, context["run_id"])
            raise RuntimeError(f"Batch runner failed or unavailable: {step}")
        finally:
            request.rmdir()

    previous = None
    for step in ("bronze", "silver", "stage", "dbt_run", "snapshot", "dbt_test", "reconcile", "backfill"):
        current = dispatch.override(task_id=step)(step)
        if previous is not None:
            previous >> current
        previous = current


olist_batch()
