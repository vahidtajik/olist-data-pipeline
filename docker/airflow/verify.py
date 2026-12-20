"""Trigger a real run through the API. Never log credentials or tokens."""

import json
import os
import sys
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

BASE = "http://127.0.0.1:8080"
DAG = "/api/v2/dags/olist_hello"


def request(path, token=None, body=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None if body is None else json.dumps(body).encode()
    with urlopen(Request(BASE + path, data=data, headers=headers), timeout=30) as response:
        return json.load(response)


def verify(batch=False, expected="success", month=None, run_id=None):
    dag_path = "/api/v2/dags/olist_batch" if batch else DAG
    token = request("/auth/token", body={
        "username": "olist",
        "password": os.environ["OLIST_ADMIN_PASSWORD"],
    })["access_token"]
    print("Authenticated to Airflow", flush=True)
    for _ in range(90):
        try:
            dag = request(dag_path, token)
            if not dag["is_paused"]:
                break
        except HTTPError as exc:
            if exc.code != 404:
                raise
        time.sleep(4)
    else:
        raise SystemExit("DAG unavailable or paused")
    run_id = run_id or "manual__olist_" + uuid4().hex
    path = dag_path + "/dagRuns"
    request(path, token, {"dag_run_id": run_id, "logical_date": None, "conf": {"month": month} if batch else {}})
    print("Triggered", dag_path, run_id, flush=True)
    for _ in range(1500 if batch else 120):
        state = request(f"{path}/{run_id}", token)["state"]
        if batch and state in ("failed", "success"):
            if state != expected:
                raise SystemExit(f"Unexpected batch state: {state}")
            for name in ("bronze", "silver", "stage", "dbt_run", "snapshot", "dbt_test", "reconcile", "backfill"):
                info = request(f"{path}/{run_id}/taskInstances/{name}", token)
                wanted = "success" if state == "success" else ("failed" if name == "bronze" else "upstream_failed")
                if info["state"] != wanted:
                    raise SystemExit(f"Unexpected {name} state: {info['state']}")
            print("VERIFIED batch", state, month, flush=True)
            return
        if state == "success":
            task = request(f"{path}/{run_id}/taskInstances/hello", token)
            if task["state"] != "success":
                raise SystemExit("hello task not successful")
            print("VERIFIED olist_hello hello success", flush=True)
            return
        if state == "failed":
            raise SystemExit("DAG failed")
        time.sleep(4)
    raise SystemExit("Timed out waiting for DAG")


if __name__ == "__main__":
    if len(sys.argv) == 4:
        verify(True, sys.argv[1], sys.argv[2], sys.argv[3])
    else:
        verify()
