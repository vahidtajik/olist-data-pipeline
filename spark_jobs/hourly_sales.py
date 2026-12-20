"""Hourly sales for a replay of an immutable Olist snapshot."""

import argparse
import os
from contextlib import closing

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

TOPIC = "olist.orders.lifecycle.v1"
DRIVER = "org.postgresql.Driver"
EVENT = "schema_version INT, order_id STRING, event_id STRING, event_type STRING, occurred_at STRING"
# Collapse the item grain before joining events. The source timestamps are timezone-naive.
LOOKUP = """
SELECT o.order_id, to_char(o.order_purchase_timestamp, 'YYYY-MM-DD"T"HH24:MI:SS') AS purchased,
       sum(i.price)::numeric(20,2) AS amount
FROM public.orders o JOIN public.order_items i USING (order_id)
WHERE o.order_status = 'delivered'
GROUP BY o.order_id, o.order_purchase_timestamp
"""
UPSERT = """
INSERT INTO olist_stream.hourly_sales AS old
    (window_start, window_end, orders, revenue, batch_id)
VALUES (?::timestamp, ?::timestamp, ?, ?::numeric, ?)
ON CONFLICT (window_start) DO UPDATE SET
    window_end = excluded.window_end, orders = excluded.orders,
    revenue = excluded.revenue, batch_id = excluded.batch_id
WHERE old.batch_id < excluded.batch_id
"""


def jdbc_url():
    return f"jdbc:postgresql://{os.environ['DB_HOST']}:{int(os.environ['DB_PORT'])}/{os.environ['DB_NAME']}"


def hourly_sales(spark):
    prices = (spark.read.format("jdbc").option("url", jdbc_url()).option("driver", DRIVER)
              .option("user", os.environ["DB_USER"]).option("password", os.environ["DB_PASSWORD"])
              .option("query", LOOKUP).load())
    messages = (spark.readStream.format("kafka")
                .option("kafka.bootstrap.servers", "kafka:9092").option("subscribe", TOPIC)
                .option("startingOffsets", "earliest").option("failOnDataLoss", "true")
                .option("maxOffsetsPerTrigger", 20000).load())
    events = (messages.selectExpr("CAST(key AS STRING) AS message_key", "CAST(value AS STRING) AS payload")
              .select("message_key", F.from_json("payload", EVENT).alias("event"))
              .select("message_key", "event.*")
              .where((F.col("schema_version") == 1) & (F.col("event_type") == "created")
                     & (F.col("message_key") == F.col("order_id"))
                     & (F.col("event_id") == F.concat("order_id", F.lit(":created")))))
    enriched = (events.join(F.broadcast(prices), "order_id")
                .where(F.col("occurred_at") == F.col("purchased"))
                .withColumn("event_time", F.to_timestamp("purchased", "yyyy-MM-dd'T'HH:mm:ss")))
    # One immutable amount per order. Keep distinct order/amount pairs in open windows.
    grouped = (enriched.withWatermark("event_time", "2 hours")
               .groupBy(F.window("event_time", "1 hour").alias("hour"))
               .agg(F.collect_set(F.struct("order_id", "amount")).alias("sales")))
    return grouped.selectExpr(
        "CAST(hour.start AS STRING) AS starts", "CAST(hour.end AS STRING) AS ends",
        "size(sales) AS orders",
        "aggregate(sales, CAST(0 AS DECIMAL(28,2)), "
        "(total, sale) -> CAST(total + sale.amount AS DECIMAL(28,2))) AS revenue",
    )


def save_windows(frame, batch_id):
    # Consume the entire stateful batch, even on retry. Only hourly totals reach the driver.
    rows = frame.collect()
    jvm = frame.sparkSession.sparkContext._jvm
    props = jvm.java.util.Properties()
    props.setProperty("user", os.environ["DB_USER"])
    props.setProperty("password", os.environ["DB_PASSWORD"])
    driver = jvm.org.postgresql.Driver()
    with closing(driver.connect(jdbc_url(), props)) as db:
        db.setAutoCommit(False)
        try:
            with closing(db.createStatement()) as stmt:
                stmt.execute("CREATE SCHEMA IF NOT EXISTS olist_stream")
                stmt.execute("""CREATE TABLE IF NOT EXISTS olist_stream.hourly_sales (
                    window_start timestamp PRIMARY KEY, window_end timestamp NOT NULL,
                    orders bigint NOT NULL, revenue numeric(28,2) NOT NULL, batch_id bigint NOT NULL
                )""")
            with closing(db.prepareStatement(UPSERT)) as update:
                for row in rows:
                    update.setString(1, row.starts)
                    update.setString(2, row.ends)
                    update.setLong(3, row.orders)
                    update.setString(4, str(row.revenue))
                    update.setLong(5, batch_id)
                    update.addBatch()
                if rows:
                    update.executeBatch()
            db.commit()
        except Exception:
            db.rollback()
            raise
    print(f"COMMITTED batch={batch_id} windows={len(rows)}", flush=True)


def run(spark, available_now=False, sink=save_windows):
    lake = os.environ["LAKE_URI"].rstrip("/")
    writer = (hourly_sales(spark).writeStream.outputMode("update")
              .option("checkpointLocation", lake + "/checkpoints/hourly-sales-v1")
              .foreachBatch(sink))
    if available_now:
        writer = writer.trigger(availableNow=True)
    else:
        writer = writer.trigger(processingTime="30 seconds")
    query = writer.start()
    query.awaitTermination()
    for progress in query.recentProgress:
        print(f"PROGRESS batch={progress.batchId} input={progress.numInputRows} "
              f"late={sum(op.numRowsDroppedByWatermark for op in progress.stateOperators)}", flush=True)


def session():
    return (SparkSession.builder.appName("olist-hourly-sales").config("spark.sql.session.timeZone", "UTC")
            .config("spark.sql.shuffle.partitions", "2").getOrCreate())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--available-now", action="store_true", help="Drain current offsets then stop")
    args = parser.parse_args()
    spark = session()
    try:
        run(spark, args.available_now)
    finally:
        spark.stop()
