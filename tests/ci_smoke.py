"""Explicit CI-only test. Requires fresh Compose volumes and synthetic credentials."""

import os
import subprocess
import sys

from bson.decimal128 import Decimal128
from sqlalchemy import inspect

from olist_pipeline.config import pg_engine
from olist_pipeline.ensure_indexes import PERMANENT
from olist_pipeline.migrate_to_mongo import mongo_collection


def run(script):
    subprocess.run([sys.executable, f"src/olist_pipeline/{script}.py"], check=True, timeout=60)


def test_compose_migration():
    expected = {"DB_HOST": "db", "MONGO_HOST": "mongo", "DB_NAME": "olist_ci",
                "MONGO_DB": "olist_ci", "DB_USER": "olist_ci", "MONGO_USER": "olist_ci"}
    if any(os.getenv(key) != value for key, value in expected.items()):
        raise RuntimeError("Requires the isolated CI Compose project")

    assert os.geteuid() != 0
    for path in ("/app", "/app/data"):
        assert os.statvfs(path).f_flag & os.ST_RDONLY

    engine = pg_engine()
    client, orders = mongo_collection()
    try:
        if inspect(engine).get_table_names(schema="public") or orders.database.list_collection_names():
            raise RuntimeError("Expected empty CI databases")
        run("apply_schema")
        with engine.begin() as conn:
            conn.exec_driver_sql("""
                INSERT INTO customers VALUES ('c', 'u', '01234', 'Santos', 'SP');
                INSERT INTO sellers VALUES ('s', '01234', 'Santos', 'SP');
                INSERT INTO zip_code_location VALUES ('01234', -23.96, -46.33);
                INSERT INTO products (product_id, product_category_name) VALUES ('p', 'livros');
                INSERT INTO product_category_name_translation VALUES ('livros', 'books');
                INSERT INTO orders VALUES
                    ('o1', 'c', 'delivered', '2018-01-01', '2018-01-02',
                     '2018-01-03', '2018-01-04', '2018-01-06');
                INSERT INTO order_items VALUES ('o1', 1, 'p', 's', '2018-01-05', 10.25, 1.50);
                INSERT INTO order_payments VALUES ('o1', 1, 'credit_card', 1, 11.75);
                INSERT INTO order_reviews VALUES
                    ('r', 'o1', 5, NULL, NULL, '2018-01-05', '2018-01-06');
            """)
        run("apply_schema")
        run("migrate_to_mongo")
        run("ensure_indexes")
        doc, = orders.find()
        assert doc["_id"] == "o1"
        assert doc["customer"]["zip_code_prefix"] == "01234"
        assert doc["items"][0]["product_category"] == "books"
        assert doc["items"][0]["price"] == Decimal128("10.25")
        assert doc["payments"][0]["payment_value"] == Decimal128("11.75")
        assert doc["reviews"][0]["review_score"] == 5

        run("migrate_to_mongo")
        run("ensure_indexes")
        assert list(orders.find()) == [doc]
        assert set(PERMANENT) <= orders.index_information().keys()
    finally:
        client.close()
        engine.dispose()
