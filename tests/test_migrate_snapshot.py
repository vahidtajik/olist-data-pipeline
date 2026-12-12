import os

import pytest
from sqlalchemy import text

from olist_pipeline.migrate_to_mongo import pg_engine, snapshot_connection


@pytest.mark.skipif(not os.getenv("DB_HOST"), reason="needs PostgreSQL (DB_HOST unset)")
def test_snapshot_connection_uses_repeatable_read():
    engine = pg_engine()
    try:
        with engine.connect() as plain:
            default_level = plain.execute(text("SHOW transaction_isolation")).scalar()
        with snapshot_connection(engine) as conn:
            level = conn.execute(text("SHOW transaction_isolation")).scalar()
        assert default_level != "repeatable read"  # control: the option is what changes it
        assert level == "repeatable read"
    finally:
        engine.dispose()