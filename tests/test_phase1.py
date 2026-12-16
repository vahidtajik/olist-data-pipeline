from unittest.mock import MagicMock, Mock

import pytest

from olist_pipeline import apply_schema, config, run_pipeline
from olist_pipeline.dataset import EXPECTED_ROWS


def test_failed_quality_gate_blocks_mongo(monkeypatch):
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        return Mock(returncode=int("tests/test_data_quality.py" in cmd))

    monkeypatch.setattr(run_pipeline.subprocess, "run", run)
    with pytest.raises(SystemExit) as error:
        run_pipeline.main()
    assert error.value.code == 1
    assert "tests/test_data_quality.py" in calls[-1]
    assert not any("src/olist_pipeline/migrate_to_mongo.py" in cmd for cmd in calls)


def test_pipeline_success_orders_checks_before_migration(monkeypatch):
    run = Mock(return_value=Mock(returncode=0))
    monkeypatch.setattr(run_pipeline.subprocess, "run", run)
    run_pipeline.main()
    steps = [call.args[0] for call in run.call_args_list]
    assert "tests/test_data_quality.py" in steps[2]
    assert "src/olist_pipeline/migrate_to_mongo.py" in steps[3]
    assert "--ignore=tests/test_data_quality.py" in steps[5]


def test_schema_fresh(monkeypatch):
    conn = MagicMock()
    monkeypatch.setattr(apply_schema, "schema_signature", lambda *_: {})
    apply_schema.apply(conn)
    conn.exec_driver_sql.assert_called_once_with(apply_schema.SQL_FILE.read_text(encoding="utf-8"))


def test_partial_schema_stops_before_ddl(monkeypatch):
    conn = MagicMock()
    monkeypatch.setattr(apply_schema, "schema_signature", lambda *_: {"orders": ()})
    with pytest.raises(SystemExit, match="incomplete schema"):
        apply_schema.apply(conn)
    conn.exec_driver_sql.assert_not_called()


@pytest.mark.parametrize("drift", [False, True])
def test_existing_schema_compared_with_reference(monkeypatch, drift):
    conn = MagicMock()
    reference = dict.fromkeys(EXPECTED_ROWS, ("columns", "constraints"))
    existing = reference.copy()
    if drift:
        existing["orders"] = ("wrong columns", "constraints")
    monkeypatch.setattr(apply_schema, "schema_signature", Mock(side_effect=[existing, reference]))
    if drift:
        with pytest.raises(SystemExit, match="schema mismatch: orders"):
            apply_schema.apply(conn)
    else:
        apply_schema.apply(conn)
    conn.begin_nested.return_value.rollback.assert_called_once()


@pytest.mark.parametrize("port", ["invalid", "0", "65536"])
def test_bad_port_fails_before_connect(monkeypatch, port):
    for key in config.DB_VARS:
        monkeypatch.setenv(key, "test")
    monkeypatch.setenv("DB_PORT", port)
    with pytest.raises(SystemExit, match="DB_PORT"):
        config.pg_engine()
