"""TASK-303: read one PostgreSQL table through JDBC and print its row count."""

import os
import sys

from pyspark.sql import SparkSession

REQUIRED = ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD")
missing = [name for name in REQUIRED if not os.getenv(name)]
if missing:
    sys.exit("Missing environment variables: " + ", ".join(missing))

spark = SparkSession.builder.appName("jdbc_count").getOrCreate()
url = f"jdbc:postgresql://{os.environ['DB_HOST']}:{os.environ['DB_PORT']}/{os.environ['DB_NAME']}"
orders = (
    spark.read.format("jdbc")
    .option("url", url)
    .option("dbtable", "orders")
    .option("user", os.environ["DB_USER"])
    .option("password", os.environ["DB_PASSWORD"])
    .option("driver", "org.postgresql.Driver")
    .load()
)
orders.printSchema()
print("orders row count:", orders.count())
spark.stop()