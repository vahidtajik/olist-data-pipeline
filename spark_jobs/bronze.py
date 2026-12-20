"""TASK-304: copy every PostgreSQL table to Parquet (bronze) and reconcile it.

Run: spark-submit /opt/spark/jobs/bronze.py
Exit code 1 if any table does not reconcile.
"""

import os
import sys
import time

from lake_common import PARTITIONS, TABLES, TS_FORMAT, compare_stats, pg_stats_sql
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

REQUIRED = ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD")
missing = [name for name in REQUIRED if not os.getenv(name)]
if missing:
    sys.exit("Missing environment variables: " + ", ".join(missing))

LAKE = os.getenv("LAKE_URI", "file:///lake").rstrip("/")
URL = f"jdbc:postgresql://{os.environ['DB_HOST']}:{os.environ['DB_PORT']}/{os.environ['DB_NAME']}"

spark = (
    SparkSession.builder.appName("bronze")
    .config("spark.sql.session.timeZone", "UTC")
    .getOrCreate()
)


def jdbc(**options):
    reader = (
        spark.read.format("jdbc")
        .option("url", URL)
        .option("user", os.environ["DB_USER"])
        .option("password", os.environ["DB_PASSWORD"])
        .option("driver", "org.postgresql.Driver")
        .option("preferTimestampNTZ", "true")  # timestamp without time zone stays without one
    )
    for key, value in options.items():
        reader = reader.option(key, value)
    return reader.load()


def lake_stats(df, spec):
    aggs = [F.count(F.lit(1)).cast("string").alias("n")]
    for col in spec["sums"]:
        aggs.append(F.sum(col).cast("string").alias(f"sum_{col}"))
    for col in spec["times"]:
        aggs.append(F.date_format(F.min(col), TS_FORMAT).alias(f"min_{col}"))
        aggs.append(F.date_format(F.max(col), TS_FORMAT).alias(f"max_{col}"))
    return df.agg(*aggs).first().asDict()


def copy_table(table):
    df = jdbc(dbtable=table)
    writer = df
    part = PARTITIONS.get(table)
    if part:
        df = df.withColumn(part["column"], F.date_format(part["source"], part["format"]))
        writer = df.write.mode("overwrite").partitionBy(part["column"])
    else:
        writer = df.write.mode("overwrite")
    writer.parquet(f"{LAKE}/bronze/{table}")


failed = 0
rows_in = rows_out = 0
print("[bronze] table | rows PostgreSQL | rows lake | status | seconds", flush=True)
for table, spec in TABLES.items():
    t0 = time.perf_counter()
    copy_table(table)
    pg = jdbc(query=pg_stats_sql(table, spec)).first().asDict()
    lake = lake_stats(spark.read.parquet(f"{LAKE}/bronze/{table}"), spec)
    rows_in += int(pg['n'])
    rows_out += int(lake['n'])
    problems = compare_stats(pg, lake)
    status = "OK" if not problems else "MISMATCH " + "; ".join(problems)
    failed += 1 if problems else 0
    print(f"[bronze] {table} | {pg['n']} | {lake['n']} | {status} | {time.perf_counter() - t0:.1f}", flush=True)

spark.stop()
print(f"[bronze] tables with problems: {failed}", flush=True)
if not failed:
    print(f"OLIST_ROWS {rows_in} {rows_out}", flush=True)
sys.exit(1 if failed else 0)