"""Run with spark-submit after the single-order CI Bronze job."""

import shutil
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from pyspark.sql import SparkSession
from silver import KEYS, run, validate_schema


def check(spark, root):
    lake = root.as_uri()
    shutil.copytree("/lake/bronze", root / "bronze")
    clean = run(spark, lake)
    assert clean == dict.fromkeys(KEYS, (1, 0, 0))

    def read(layer, table):
        return spark.read.parquet(f"{lake}/{layer}/{table}")

    def extend(table, *variants):
        original = read("bronze", table)
        row, = original.collect()
        extra = [row.asDict() | changes for changes in variants]
        batch = spark.createDataFrame(extra, original.schema)
        writer = batch.write.mode("append")
        if table == "orders":
            writer = writer.partitionBy("purchase_month")
        writer.parquet(f"{lake}/bronze/{table}")

    assert read("silver", "products").first().product_category == "books"
    try:
        validate_schema("customers", read("bronze", "customers").drop("customer_city"))
    except ValueError:
        pass
    else:
        raise AssertionError("Missing column passed schema validation")

    extend("customers", {"customer_id": None}, {"customer_id": "dup"}, {"customer_id": "dup"})
    extend("products", {"product_id": "p2", "product_category_name": "outro"},
           {"product_id": "p3", "product_category_name": None})
    original = read("bronze", "orders").first()
    extend("orders", {"order_id": "late", "order_delivered_customer_date": None},
           {"order_id": "bad", "order_status": "invalid"},
           {"order_id": "orphan", "customer_id": "dup"},
           {"order_id": "dates", "order_approved_at": None,
            "order_delivered_customer_date": original.order_purchase_timestamp})
    extend("order_items", {"order_item_id": 2, "price": Decimal("0"), "freight_value": Decimal("-1")},
           {"order_item_id": 3, "seller_id": "absent", "product_id": "absent"})
    extend("order_payments", {"payment_sequential": 2, "payment_value": Decimal("0"), "payment_installments": 0},
           {"order_id": "bad"})
    report = run(spark, lake)
    assert report["orders"] == (2, 1, 3)
    assert report["order_payments"] == (2, 1, 1)
    assert report["order_items"] == (1, 0, 2)
    assert report["customers"] == (1, 0, 3)

    def reasons(table):
        return sorted(sorted(r.reject_reasons) for r in read("quarantine", table).collect())

    assert reasons("customers") == [["duplicate_key"], ["duplicate_key"], ["null_key"]]
    assert reasons("orders") == [["date_order"], ["orphan_customers"], ["unknown_status"]]
    assert reasons("order_items") == [["invalid_freight", "invalid_price"],
                                      ["orphan_products", "orphan_sellers"]]
    assert reasons("order_payments") == [["orphan_orders"]]
    assert read("silver", "orders").filter("order_id = 'late'").first().dq_flags == ["missing_delivery"]
    payment = read("silver", "order_payments").filter("payment_sequential = 2").first()
    assert set(payment.dq_flags) == {"nonpositive_payment", "invalid_installments"}
    assert {p.product_category for p in read("silver", "products").collect()} == {
        "books", "outro", "unknown"
    }
    print("[silver] clean and corrupted Bronze fixtures passed", flush=True)


if __name__ == "__main__":
    session = (SparkSession.builder.appName("check-silver")
               .config("spark.sql.session.timeZone", "UTC")
               .config("spark.sql.shuffle.partitions", "2").getOrCreate())
    try:
        with TemporaryDirectory() as tmp:
            check(session, Path(tmp))
    finally:
        session.stop()
