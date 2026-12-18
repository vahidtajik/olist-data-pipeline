"""Trigger a real run through the API. Never log credentials or tokens."""

import json
import os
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


def verify():
    token = request("/auth/token", body={
        "username": "olist",
        "password": os.environ["OLIST_ADMIN_PASSWORD"],
    })["access_token"]
    print("Authenticated to Airflow", flush=True)
    for _ in range(90):
        try:
            dag = request(DAG, token)
            if not dag["is_paused"]:
                break
        except HTTPError as exc:
            if exc.code != 404:
                raise
        time.sleep(4)
    else:
        raise SystemExit("DAG unavailable or paused")
    run_id = "manual__olist_" + uuid4().hex
    path = DAG + "/dagRuns"
    request(path, token, {"dag_run_id": run_id, "logical_date": None})
    print("Triggered olist_hello", run_id, flush=True)
    for _ in range(120):
        state = request(f"{path}/{run_id}", token)["state"]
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
    verify()
