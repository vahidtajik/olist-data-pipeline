"""TASK-305. Validate typed Bronze tables and separate suspect and rejected rows."""

import os
from itertools import combinations

from lake_common import TABLES
from pyspark.sql import SparkSession, Window
from pyspark.sql import functions as F

KEYS = {
    "customers": ["customer_id"],
    "sellers": ["seller_id"],
    "product_category_name_translation": ["product_category_name"],
    "products": ["product_id"],
    "zip_code_location": ["zip_code_prefix"],
    "orders": ["order_id"],
    "order_items": ["order_id", "order_item_id"],
    "order_payments": ["order_id", "payment_sequential"],
    "order_reviews": ["review_id", "order_id"],
}
PARENTS = {
    "orders": ["customers"],
    "order_items": ["orders", "products", "sellers"],
    "order_payments": ["orders"],
    "order_reviews": ["orders"],
}
PAYMENT_TYPES = "credit_card boleto voucher debit_card not_defined".split()
MONEY = {"order_items": ("price", "freight_value"), "order_payments": ("payment_value",)}
STATUSES = "delivered shipped canceled unavailable invoiced processing created approved".split()
INTS = set("""
    order_item_id payment_sequential payment_installments review_score product_name_length
    product_description_length product_photos_qty product_weight_g product_length_cm
    product_height_cm product_width_cm
""".split())
COLUMNS = {
    "customers": "customer_id customer_unique_id customer_zip_code_prefix customer_city customer_state",
    "sellers": "seller_id seller_zip_code_prefix seller_city seller_state",
    "products": ("product_id product_category_name product_name_length product_description_length "
                 "product_photos_qty product_weight_g product_length_cm product_height_cm product_width_cm"),
    "product_category_name_translation": "product_category_name product_category_name_english",
    "zip_code_location": "zip_code_prefix latitude longitude",
    "orders": "order_id customer_id order_status purchase_month",
    "order_items": "order_id order_item_id product_id seller_id price freight_value",
    "order_payments": "order_id payment_sequential payment_type payment_installments payment_value",
    "order_reviews": "review_id order_id review_score review_comment_title review_comment_message",
}


def validate_schema(name, df):
    types = {col: "int" if col in INTS else "string" for col in COLUMNS[name].split()}
    types.update(dict.fromkeys(TABLES[name]["times"], "timestamp_ntz"))
    for col in types.keys() & {"price", "freight_value", "payment_value"}:
        types[col] = "decimal(10,2)"
    if name == "zip_code_location":
        types.update(latitude="double", longitude="double")
    if dict(df.dtypes) != types:
        raise ValueError(f"Unexpected Bronze schema for {name}: {df.dtypes}, expected {types}")


def labels(rules):
    return F.array_compact(F.array(*[
        F.when(condition, F.lit(label)) for label, condition in rules.items()
    ]).cast("array<string>"))


def classify(name, df, accepted):
    keys = KEYS[name]
    duplicate = F.count("*").over(Window.partitionBy(*keys)) > 1
    rejects = {"null_key": F.exists(F.array(*[F.col(k).isNull() for k in keys]), lambda x: x),
               "duplicate_key": duplicate}
    flags = {}
    markers = []
    for parent in PARENTS.get(name, []):
        marker = f"_found_{parent}"
        markers.append(marker)
        lookup = accepted[parent].select(*KEYS[parent]).withColumn(marker, F.lit(True))
        df = df.join(lookup, KEYS[parent], "left")
        rejects[f"orphan_{parent}"] = F.col(marker).isNull()

    if name == "products":
        df = df.join(accepted["product_category_name_translation"].drop("dq_flags"),
                     "product_category_name", "left")
        df = df.withColumn("product_category", F.coalesce(
            "product_category_name_english", "product_category_name", F.lit("unknown")
        )).drop("product_category_name_english")
    elif name == "orders":
        rejects["unknown_status"] = df.order_status.isNull() | ~df.order_status.isin(STATUSES)
        rejects["missing_date"] = (df.order_purchase_timestamp.isNull()
                                   | df.order_estimated_delivery_date.isNull())
        dates = [df.order_purchase_timestamp, df.order_approved_at,
                 df.order_delivered_carrier_date, df.order_delivered_customer_date]
        flags["date_order"] = F.exists(
            F.array(*[a > b for a, b in combinations(dates, 2)]), lambda x: x
        )
        flags["missing_delivery"] = ((df.order_status == "delivered")
                                     & df.order_delivered_customer_date.isNull())
        flags["canceled_with_delivery"] = ((df.order_status == "canceled")
                                           & df.order_delivered_customer_date.isNotNull())
    elif name == "order_reviews":
        rejects["invalid_review_score"] = df.review_score.isNull() | ~df.review_score.between(1, 5)
    elif name == "order_items":
        rejects["invalid_price"] = df.price.isNull() | (df.price <= 0)
        rejects["invalid_freight"] = df.freight_value.isNull() | (df.freight_value < 0)
    elif name == "order_payments":
        rejects["missing_payment_value"] = df.payment_value.isNull()
        rejects["unknown_payment_type"] = df.payment_type.isNull() | ~df.payment_type.isin(PAYMENT_TYPES)
        rejects["missing_installments"] = df.payment_installments.isNull()
        flags["nonpositive_payment"] = df.payment_value <= 0
        flags["invalid_installments"] = ((df.payment_type == "credit_card")
                                         & (df.payment_installments < 1))

    result = df.withColumn("dq_flags", labels(flags)).withColumn("reject_reasons", labels(rejects))
    return result.drop(*markers) if markers else result


def metrics(df, amounts, *, count_flags=False):
    expressions = [F.count("*").alias("rows")]
    if count_flags:
        expressions.append(F.count_if(F.size("dq_flags") > 0).alias("flagged"))
    for col in amounts:
        expressions.extend([
            F.count(col).alias(f"{col}_present"),
            F.coalesce(F.sum(col), F.lit(0)).alias(col),
        ])
    return df.agg(*expressions).first().asDict()


def reconcile(name, bronze, silver, quarantine):
    amounts = MONEY.get(name, ())
    source = metrics(bronze, amounts)
    kept = metrics(silver, amounts, count_flags=True)
    rejected = metrics(quarantine, amounts)
    for key, value in source.items():
        if value != kept[key] + rejected[key]:
            raise RuntimeError(f"Reconciliation failed for {name}.{key}: "
                               f"{value} != {kept[key]} + {rejected[key]}")
        if key in amounts:
            print(f"[silver] {name}.{key} input={value} kept={kept[key]} quarantine={rejected[key]}")
    print(f"[silver] {name} input={source['rows']} kept={kept['rows']} "
          f"flagged={kept['flagged']} quarantine={rejected['rows']}", flush=True)
    return kept["rows"], kept["flagged"], rejected["rows"]


def run(spark, lake):
    bronze = {name: spark.read.parquet(f"{lake}/bronze/{name}") for name in KEYS}
    for name, df in bronze.items():
        validate_schema(name, df)

    accepted = {}
    report = {}
    for name, df in bronze.items():
        rows = classify(name, df, accepted).persist()
        good = F.size("reject_reasons") == 0
        target = f"{lake}/silver/{name}"
        quarantine = f"{lake}/quarantine/{name}"
        try:
            rows.filter(good).drop("reject_reasons").write.mode("overwrite").parquet(target)
            rows.filter(~good).write.mode("overwrite").parquet(quarantine)
        finally:
            rows.unpersist()
        accepted[name] = spark.read.parquet(target)
        report[name] = reconcile(name, df, accepted[name], spark.read.parquet(quarantine))
    return report


if __name__ == "__main__":
    session = SparkSession.builder.appName("silver").config("spark.sql.session.timeZone", "UTC").getOrCreate()
    try:
        report = run(session, os.getenv("LAKE_URI", "file:///lake").rstrip("/"))
        rows_in = sum(kept + rejected for kept, _, rejected in report.values())
        rows_out = sum(kept for kept, _, _ in report.values())
        print(f"OLIST_ROWS {rows_in} {rows_out}", flush=True)
    finally:
        session.stop()
