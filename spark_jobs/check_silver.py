"""Run with spark-submit after the single-order CI Bronze job."""

import shutil
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from pyspark.sql import SparkSession
from pyspark.sql import functions as F
from silver import KEYS, reconcile, run, validate_schema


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
           {"order_id": "cancel", "order_status": "canceled"},
           {"order_id": "dates", "order_approved_at": None,
            "order_delivered_customer_date": original.order_purchase_timestamp})
    extend("order_items", {"order_item_id": 2, "price": Decimal("0"), "freight_value": Decimal("-1")},
           {"order_item_id": 3, "seller_id": "absent", "product_id": "absent"})
    extend("order_payments", {"payment_sequential": 2, "payment_value": Decimal("0"), "payment_installments": 0},
           {"order_id": "bad"}, {"order_id": "dates"},
           {"payment_sequential": 3, "payment_value": None},
           {"payment_sequential": 4, "payment_type": "other"},
           {"payment_sequential": 5, "payment_type": None},
           {"payment_sequential": 6, "payment_installments": None})
    extend("order_reviews", {"order_id": "dates"}, {"review_id": "low", "review_score": 0},
           {"review_id": "high", "review_score": 6}, {"review_id": "missing", "review_score": None})
    report = run(spark, lake)
    assert report["orders"] == (4, 3, 2)
    assert report["order_payments"] == (3, 1, 5)
    assert report["order_reviews"] == (2, 0, 3)
    assert report["order_items"] == (1, 0, 2)
    assert report["customers"] == (1, 0, 3)

    def reasons(table):
        return sorted(sorted(r.reject_reasons) for r in read("quarantine", table).collect())

    assert reasons("customers") == [["duplicate_key"], ["duplicate_key"], ["null_key"]]
    assert reasons("orders") == [["orphan_customers"], ["unknown_status"]]
    assert reasons("order_items") == [["invalid_freight", "invalid_price"],
                                      ["orphan_products", "orphan_sellers"]]
    assert reasons("order_payments") == [
        ["missing_installments"], ["missing_payment_value"], ["orphan_orders"],
        ["unknown_payment_type"], ["unknown_payment_type"],
    ]
    assert reasons("order_reviews") == [["invalid_review_score"]] * 3
    orders = read("silver", "orders")
    assert orders.filter("order_id = 'dates'").first().dq_flags == ["date_order"]
    assert orders.filter("order_id = 'cancel'").first().dq_flags == ["canceled_with_delivery"]
    payments = read("silver", "order_payments")
    assert payments.filter("order_id = 'dates'").first().payment_value == Decimal("11.75")

    # Keep row counts unchanged while corrupting one cent or replacing NULL with zero.
    source = read("bronze", "order_payments")
    rejected = read("quarantine", "order_payments")
    tampered = payments.withColumn("payment_value", F.when(
        F.col("order_id") == "dates", F.lit(Decimal("11.76"))
    ).otherwise(F.col("payment_value")))
    for good, bad, key in (
        (tampered, rejected, "payment_value"),
        (payments, rejected.fillna({"payment_value": 0}), "payment_value_present"),
    ):
        try:
            reconcile("order_payments", source, good, bad)
        except RuntimeError as exc:
            assert f"order_payments.{key}:" in str(exc)
        else:
            raise AssertionError(f"Undetected mismatch for {key}")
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
