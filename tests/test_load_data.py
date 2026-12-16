from unittest.mock import MagicMock, Mock

import pandas as pd
import pytest

from olist_pipeline import load_data as loader


@pytest.fixture
def db(monkeypatch):
    engine = MagicMock()
    monkeypatch.setattr(loader, "make_engine", lambda: engine)
    monkeypatch.setattr("sys.argv", ["load_data.py"])
    monkeypatch.setattr(loader, "read", Mock(side_effect=AssertionError("unexpected CSV read")))
    return engine.begin.return_value


def mock_counts(monkeypatch, *snapshots):
    monkeypatch.setattr(loader, "count_rows", Mock(side_effect=snapshots))


def test_matching_counts_skip_without_writing(db, monkeypatch):
    mock_counts(monkeypatch, loader.EXPECTED_ROWS.copy())
    loader.main()
    db.__enter__.return_value.execute.assert_not_called()
    loader.read.assert_not_called()


@pytest.mark.parametrize("actual", [0, 50000, 99442])
def test_partial_or_extra_data_stops_pipeline(db, monkeypatch, actual):
    mock_counts(monkeypatch, dict(loader.EXPECTED_ROWS, orders=actual))
    with pytest.raises(SystemExit, match=f"orders: expected 99441, got {actual}"):
        loader.main()
    db.__enter__.return_value.execute.assert_not_called()
    loader.read.assert_not_called()


def test_missing_table_is_not_empty(db):
    conn = db.__enter__.return_value
    conn.execute.return_value.scalar.return_value = None
    with pytest.raises(SystemExit, match="missing table public.customers"):
        loader.main()
    loader.read.assert_not_called()


@pytest.mark.parametrize("reload", [False, True])
def test_load_checks_all_tables_before_commit(db, monkeypatch, reload):
    initial = dict.fromkeys(loader.EXPECTED_ROWS, 0)
    final = loader.EXPECTED_ROWS.copy()
    if reload:
        monkeypatch.setattr("sys.argv", ["load_data.py", "--reload"])
        initial["orders"] = 3
        final["orders"] = 50000
    mock_counts(monkeypatch, initial, final)
    # Exercise the orchestration without reading CSVs or connecting to a database.
    monkeypatch.setattr(loader, "read", lambda *args, **kwargs: MagicMock(spec=pd.DataFrame))
    monkeypatch.setattr(loader.pd, "to_datetime", Mock())
    monkeypatch.setattr(loader, "load", Mock())
    if reload:
        with pytest.raises(SystemExit, match="orders: expected 99441, got 50000"):
            loader.main()
        assert db.__exit__.call_args.args[0] is SystemExit
        execute = db.__enter__.return_value.execute
        execute.assert_called_once()
        sql = str(execute.call_args.args[0])
        assert sql.endswith(" RESTRICT")
        assert "CASCADE" not in sql
        for table in loader.EXPECTED_ROWS:
            assert f"public.{table}" in sql
    else:
        loader.main()
        db.__exit__.assert_called_once_with(None, None, None)
        db.__enter__.return_value.execute.assert_not_called()
    assert [call.args[1] for call in loader.load.call_args_list] == list(loader.EXPECTED_ROWS)
