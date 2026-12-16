import os
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from olist_pipeline import compare_sql_mongo as compare
from olist_pipeline import mongo_explain as explain
from olist_pipeline.ensure_indexes import CANDIDATES, PERMANENT, ensure_indexes


def test_permanent_indexes_are_known_and_order_status_is_excluded():
    assert set(PERMANENT) <= set(CANDIDATES)
    assert "idx_order_status" not in CANDIDATES


def test_ensure_indexes_creates_named_indexes():
    coll = MagicMock()
    coll.index_information.return_value = {"_id_": {}, "idx_customer_unique_id": {}}
    result = ensure_indexes(coll, ["idx_customer_unique_id"])
    coll.create_index.assert_called_once_with(
        "customer.customer_unique_id", name="idx_customer_unique_id"
    )
    assert result == ["_id_", "idx_customer_unique_id"]


@pytest.mark.skipif(not os.getenv("MONGO_HOST"), reason="needs MongoDB (MONGO_HOST unset)")
def test_ensure_indexes_is_idempotent_on_a_real_collection():
    from olist_pipeline.migrate_to_mongo import mongo_collection

    client, orders = mongo_collection()
    tmp = orders.database["orders_index_test_" + uuid4().hex]  # temporary collection, never the real one
    try:
        tmp.insert_one({"_id": "x", "customer": {"customer_unique_id": "u"}, "items": []})
        first = ensure_indexes(tmp, PERMANENT)
        second = ensure_indexes(tmp, PERMANENT)
        assert first == second
        tmp.create_index("order_status", name=explain.TRIAL)
        explain.drop_trial(tmp)
        assert sorted(tmp.index_information()) == first
        assert "idx_customer_unique_id" in second
    finally:
        tmp.drop()
        client.close()

def test_trial_cleanup_only_drops_status():
    coll = MagicMock()
    coll.index_information.return_value = {
        name: {"key": [(key, 1)]} for name, key in CANDIDATES.items()
    }
    explain.drop_trial(coll)
    coll.drop_index.assert_not_called()
    coll.index_information.return_value[explain.TRIAL] = {"key": [("order_status", 1)]}
    explain.drop_trial(coll)
    coll.drop_index.assert_called_once_with(explain.TRIAL)


@pytest.mark.parametrize("definition", [
    {"key": [("other", 1)]},
    {"key": [("order_status", 1)], "unique": True},
])
def test_refuse_unexpected_trial_definition(definition):
    coll = MagicMock()
    coll.index_information.return_value = {explain.TRIAL: definition}
    with pytest.raises(SystemExit):
        explain.drop_trial(coll)
    coll.drop_index.assert_not_called()


def test_alternating_scans_exclude_warmup(monkeypatch):
    db = MagicMock()
    monkeypatch.setattr(explain, "RUNS", 2)
    db.command.return_value = {
        "queryPlanner": {"winningPlan": {"stage": "COLLSCAN"}},
        "executionStats": {"nReturned": 7},
    }
    results = explain.samples(db, {"order_status": "canceled"}, True)
    assert len(results["auto"]) == len(results["scan"]) == 2
    hints = [call.args[0]["explain"].get("hint") for call in db.command.call_args_list]
    scan = {"$natural": 1}
    assert hints == [scan, None, None, scan, scan, None]


def test_scan_comparison_rejects_different_counts(monkeypatch):
    db = MagicMock()
    monkeypatch.setattr(explain, "RUNS", 1)
    db.command.side_effect = [
        {"queryPlanner": {"winningPlan": {"stage": "COLLSCAN"}}, "executionStats": {"nReturned": n}}
        for n in [5, 5, 5, 6]
    ]
    with pytest.raises(ValueError, match="count changed"):
        explain.samples(db, {}, True)


def test_nearest_rank_p95():
    assert compare.percentile(list(range(1, 201)), 0.95) == 190
    assert compare.percentile([1, 2, 3, 4, 5], 0.95) == 5


def test_pg_plan_traverses_nested_joins():
    plan = {"Plans": [{"Relation Name": "products", "Node Type": "Seq Scan"},
                      {"Plans": [{"Relation Name": "orders", "Node Type": "Index Scan",
                                  "Index Name": "orders_pkey"}]}]}
    assert list(compare.relation_scans(plan, "orders")) == ["Index Scan orders_pkey"]


@pytest.mark.parametrize("module,flags", [
    (compare, ["--create-pg-indexes", "--drop-pg-indexes"]),
    (explain, ["--create-indexes", "--drop-indexes"]),
    (explain, ["--drop"]),
])
def test_refuse_ambiguous_index_commands(monkeypatch, module, flags):
    monkeypatch.setattr("sys.argv", ["index-tool", *flags])
    with pytest.raises(SystemExit) as exc:
        module.main()
    assert exc.value.code == 2
