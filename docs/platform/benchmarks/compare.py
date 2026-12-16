"""Compare three warm queries on an isolated copy of the Olist Bronze release."""

import json
import os
import statistics
import sys
import time
from pathlib import Path

QUERIES = {
    "status": "SELECT order_status, count(*) FROM orders GROUP BY order_status",
    "payment": "SELECT payment_type, count(*), sum(cents) FROM payments GROUP BY payment_type",
    "april": ("SELECT order_status, count(*) FROM orders "
              "WHERE purchase_month = '2018-04' GROUP BY order_status"),
}
ROOT = Path("/lake")


def measure(engine, queries):
    results = {}
    samples = {key: [] for key in queries}
    for i in range(6):
        names = list(queries)
        for key in names[i % len(names):] + names[:i % len(names)]:
            start = time.perf_counter()
            rows = queries[key]()
            ms = (time.perf_counter() - start) * 1000
            normalized = sorted([[str(k), *map(int, nums)] for k, *nums in rows])
            if not i:
                results[key] = normalized
            elif results[key] != normalized:
                raise RuntimeError(f"Unstable output for {engine} {key}")
            else:
                samples[key].append(round(ms, 3))
    for key, times in samples.items():
        print(f"BENCH {engine} {key} median_ms={statistics.median(times)} samples={times}", flush=True)
    return results


def export(frame, name):
    frame.coalesce(1).write.csv(str(ROOT / name))


def spark_run():
    from pyspark.sql import SparkSession
    from pyspark.sql import functions as F

    session = SparkSession.builder.appName("olist-bench").getOrCreate()
    session.sparkContext.setLogLevel("WARN")
    print("VERSION Spark", session.version, flush=True)
    orders = session.read.parquet("/bronze-source/bronze/orders")
    payments = session.read.parquet("/bronze-source/bronze/order_payments").select(
        "payment_type", (F.col("payment_value") * 100).cast("long").alias("cents")
    )
    if orders.count() != 99441 or payments.count() != 103886:
        raise ValueError("Expected full Olist release")
    orders.createOrReplaceTempView("orders")
    payments.createOrReplaceTempView("payments")
    export(orders.select("order_status", "purchase_month"), "orders")
    export(payments, "payments")

    # Hold columns, format and partitioning constant for the small-files comparison.
    for n in (1, 25):
        path = str(ROOT / f"layout{n}")
        orders.repartition(n).write.parquet(path)
        session.read.parquet(path).createOrReplaceTempView(f"layout{n}")
        files = list(Path(path).glob("*.parquet"))
        print("LAYOUT", n, len(files), sum(p.stat().st_size for p in files), flush=True)
    queries = dict(QUERIES)
    for n in (1, 25):
        queries[f"files{n}"] = QUERIES["status"].replace("FROM orders", f"FROM layout{n}")
    queries["unpruned"] = QUERIES["april"].replace(
        "purchase_month = '2018-04'",
        "order_purchase_timestamp >= TIMESTAMP_NTZ '2018-04-01 00:00:00' "
        "AND order_purchase_timestamp < TIMESTAMP_NTZ '2018-05-01 00:00:00'"
    )
    for key, sql in queries.items():
        print("EXPLAIN Spark", key, flush=True)
        session.sql(sql).explain()
    results = measure("Spark", {k: lambda s=s: session.sql(s).collect() for k, s in queries.items()})
    if results["unpruned"] != results["april"] or not (
        results["files1"] == results["files25"] == results["status"]
    ):
        raise RuntimeError("Spark variants disagree")
    (ROOT / "answers.json").write_text(json.dumps({k: results[k] for k in QUERIES}))
    session.stop()


def other_engines():
    import pandas as pd
    import psycopg

    print("VERSION pandas", pd.__version__, "Python", sys.version.split()[0], flush=True)
    expected = json.loads((ROOT / "answers.json").read_text())
    frames = {}
    cols = {"orders": ["order_status", "purchase_month"], "payments": ["payment_type", "cents"]}
    for name, names in cols.items():
        file, = (ROOT / name).glob("*.csv")
        frames[name] = pd.read_csv(file, names=names)
    orders, payments = frames["orders"], frames["payments"]
    results = measure("pandas", {
        "status": lambda: list(orders.groupby("order_status").size().items()),
        "payment": lambda: list(payments.groupby("payment_type").cents.agg(["count", "sum"]).itertuples(name=None)),
        "april": lambda: list(orders[orders.purchase_month == "2018-04"].groupby("order_status").size().items()),
    })
    if results != expected:
        raise RuntimeError("pandas differs from Spark")

    with psycopg.connect(host="pg", dbname="bench", user="bench", password=os.environ["PGPASSWORD"],
                         connect_timeout=10, prepare_threshold=None) as conn:
        print("VERSION PostgreSQL", conn.execute("SHOW server_version").fetchone()[0], flush=True)
        conn.execute("CREATE TEMP TABLE orders(order_status text, purchase_month text)")
        conn.execute("CREATE TEMP TABLE payments(payment_type text, cents bigint)")
        for name in cols:
            file, = (ROOT / name).glob("*.csv")
            with conn.cursor().copy(f"COPY {name} FROM STDIN WITH (FORMAT CSV)") as copy:
                copy.write(file.read_bytes())
            conn.execute(f"ANALYZE {name}")
        for key, sql in QUERIES.items():
            print("EXPLAIN PostgreSQL", key, flush=True)
            for row in conn.execute("EXPLAIN " + sql):
                print(row[0])
        results = measure("PostgreSQL", {k: lambda s=s: conn.execute(s).fetchall() for k, s in QUERIES.items()})
        if results != expected:
            raise RuntimeError("PostgreSQL differs from Spark")
    print("ANSWERS", json.dumps(expected, sort_keys=True), flush=True)


if __name__ == "__main__":
    {"spark": spark_run, "compare": other_engines}[sys.argv[1]]()
