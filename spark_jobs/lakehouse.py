"""Compare an isolated Delta order table with explicitly managed Parquet snapshots."""

from pathlib import Path
from tempfile import TemporaryDirectory

from pyspark.sql import SparkSession

BASE = """
    SELECT * FROM VALUES
    ('o1', 'approved', 1), ('o2', 'shipped', 2)
    AS orders(order_id, order_status, revision)
"""
CHANGES = """
    SELECT * FROM VALUES
    ('o1', 'delivered', 3), ('o2', 'approved', 1), ('o3', 'created', 1)
    AS updates(order_id, order_status, revision)
"""
ORIGINAL = [("o1", "approved", 1), ("o2", "shipped", 2)]
MERGED = [("o1", "delivered", 3), ("o2", "shipped", 2), ("o3", "created", 1)]


def verify(frame, expected, label):
    actual = sorted(tuple(row) for row in frame.collect())
    if actual != expected:
        raise AssertionError(f"{label}: expected {expected}, received {actual}")


def demo(spark, root):
    delta = (root / "delta").as_uri()
    table = f"delta.`{delta}`"
    original = (root / "plain-v0").as_uri()
    current = (root / "plain-v1").as_uri()
    compact = (root / "plain-v2").as_uri()
    base = spark.sql(BASE)
    changes = spark.sql(CHANGES)
    base.coalesce(1).write.format("delta").save(delta)
    base.coalesce(1).write.parquet(original)
    changes.createOrReplaceTempView("updates")
    merge = f"""
        MERGE INTO {table} t USING updates s ON t.order_id = s.order_id
        WHEN MATCHED AND s.revision > t.revision THEN UPDATE SET *
        WHEN NOT MATCHED THEN INSERT *
    """
    for _ in range(2):
        spark.sql(merge).collect()
        verify(spark.read.format("delta").load(delta), MERGED, "Delta MERGE")
    # A plain append retains both old and new records. Reconcile keys explicitly.
    prior = spark.read.parquet(original)
    prior.createOrReplaceTempView("prior_orders")
    appended = prior.unionByName(changes).count()
    if appended != 5:
        raise AssertionError("Expected five rows from a naive append")
    rewritten = spark.sql("""
        SELECT order_id, order_status, revision FROM (
            SELECT *, row_number() OVER (PARTITION BY order_id ORDER BY revision DESC, priority) AS rn
            FROM (SELECT *, 0 AS priority FROM prior_orders UNION ALL SELECT *, 1 FROM updates) candidates
        ) ranked WHERE rn=1
    """)
    rewritten.coalesce(1).write.parquet(current)
    verify(spark.read.parquet(current), MERGED, "Parquet rewrite")
    print("VERIFIED MERGE corrected o1, rejected stale o2, inserted o3, replay stable; Parquet 5 -> 3")

    # A new optional attribute is introduced only for the appended orders.
    extra = spark.sql("""
        SELECT * FROM VALUES
        ('o4','approved',1,'SP'), ('o5','delivered',2,'RJ'),
        ('o6','shipped',1,'MG'), ('o7','created',1,'BA')
        AS more(order_id, order_status, revision, customer_state)
    """).repartition(4)
    extra.write.mode("append").option("mergeSchema", "true").format("delta").save(delta)
    extra.write.mode("append").parquet(current)
    expected = [(*row, None) for row in MERGED] + [
        ("o4", "approved", 1, "SP"), ("o5", "delivered", 2, "RJ"),
        ("o6", "shipped", 1, "MG"), ("o7", "created", 1, "BA"),
    ]
    columns = ["order_id", "order_status", "revision", "customer_state"]
    plain = spark.read.option("mergeSchema", "true").parquet(current).select(*columns)
    verify(plain, expected, "Parquet schema merge")
    verify(spark.read.format("delta").load(delta).select(*columns), expected, "Delta schema merge")
    print("VERIFIED additive evolution: 3 old rows with NULL, 4 new rows with state")

    def active_files():
        return spark.sql(f"DESCRIBE DETAIL {table}").first()["numFiles"]

    before = active_files()
    spark.sql(f"OPTIMIZE {table}").collect()
    after = active_files()
    plain_before = len(plain.inputFiles())
    plain.coalesce(1).write.parquet(compact)
    packed = spark.read.parquet(compact)
    plain_after = len(packed.inputFiles())
    if not (0 < after < before and 0 < plain_after < plain_before):
        raise AssertionError(f"No compaction: {before}, {after}, {plain_before}, {plain_after}")
    verify(spark.read.format("delta").load(delta).select(*columns), expected, "Delta compacted")
    verify(packed.select(*columns), expected, "Parquet compacted")
    print(f"VERIFIED compaction: Delta {before}->{after}, Parquet {plain_before}->{plain_after}, 7 rows")

    old = spark.read.format("delta").option("versionAsOf", 0).load(delta)
    verify(old, ORIGINAL, "Delta version zero after compaction")
    verify(spark.read.parquet(original), ORIGINAL, "manual Parquet backup")
    if old.columns != columns[:3]:
        raise AssertionError("Prior schema was not preserved")
    print("VERIFIED time travel: version 0 preserved two original rows and the old schema")
    spark.sql(f"DESCRIBE HISTORY {table}").select("version", "operation").show(truncate=False)


if __name__ == "__main__":
    with TemporaryDirectory(prefix="olist-delta-") as directory:
        root = Path(directory)
        spark = (SparkSession.builder.appName("olist-lakehouse")
                 .config("spark.sql.warehouse.dir", (root / "warehouse").as_uri()).getOrCreate())
        try:
            spark.sparkContext.setLogLevel("WARN")
            demo(spark, root)
        finally:
            spark.stop()
