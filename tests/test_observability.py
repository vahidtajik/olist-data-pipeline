import json

import pytest

from dbt.check_lineage import FACTS, check
from docker.airflow.task_metrics import measure


def test_missing_lineage():
    parents = {}
    for table, fact in FACTS.items():
        stage = f"model.olist.stg_{table}"
        parents[stage] = [f"source.olist.silver.{table}"]
        parents[f"model.olist.{fact}"] = [stage]
    check(parents)
    parents["model.olist.fact_orders"] = []
    with pytest.raises(ValueError, match="fact_orders"):
        check(parents)


def test_attempt_logging(capsys):
    def sql(*args, **kwargs):
        pass

    with pytest.raises(ValueError):
        with measure(sql, "r", "stage", 1, "2018-01") as counts:
            counts[:] = [9, 4]
            raise ValueError("private detail")
    with measure(sql, "r", "stage", 2, "2018-01") as counts:
        counts[:] = [9, 9]
    output = capsys.readouterr().out
    assert "private detail" not in output
    failed, retry = map(json.loads, output.splitlines())
    assert (failed["attempt"], failed["status"], failed["rows_in"], failed["rows_out"]) == (1, "failed", None, None)
    assert (retry["attempt"], retry["status"], retry["rows_in"], retry["rows_out"]) == (2, "success", 9, 9)
    for event in (failed, retry):
        assert event["run_id"] == "r" and event["task_id"] == "stage"
        assert event["duration_ms"] >= 0
