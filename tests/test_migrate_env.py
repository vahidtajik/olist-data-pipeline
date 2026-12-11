import pytest

from olist_pipeline.config import DB_VARS, MONGO_VARS
from olist_pipeline.migrate_to_mongo import mongo_collection, pg_engine


def test_pg_engine_exits_clearly_when_db_env_is_missing(monkeypatch):
    for name in DB_VARS:
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(SystemExit) as exc:
        pg_engine()
    assert "DB_HOST" in str(exc.value)


def test_mongo_collection_exits_clearly_when_mongo_env_is_missing(monkeypatch):
    for name in MONGO_VARS:
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(SystemExit) as exc:
        mongo_collection()
    assert "MONGO_HOST" in str(exc.value)