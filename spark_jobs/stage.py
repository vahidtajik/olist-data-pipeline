"""TASK-308. Load a completed, immutable Silver snapshot into PostgreSQL."""

import os
from contextlib import closing
from decimal import Decimal
from uuid import uuid4

from pyspark.sql import SparkSession
from silver import KEYS, MONEY, metrics, validate_schema

DRIVER = "org.postgresql.Driver"


def connect(spark, url, user, password):
    jvm = spark.sparkContext._jvm
    props = jvm.java.util.Properties()
    props.setProperty("user", user)
    props.setProperty("password", password)
    return jvm.org.postgresql.Driver().connect(url, props)


def check_table(stmt, relation, name, expected):
    amounts = MONEY.get(name, ())
    fields = ["count(*)", "count(*) FILTER (WHERE cardinality(dq_flags) > 0)"]
    fields.extend(f"coalesce(sum({c}),0)" for c in amounts)
    with closing(stmt.executeQuery(f"SELECT {', '.join(fields)} FROM {relation}")) as rs:
        rs.next()
        actual = [Decimal(rs.getString(i + 1)) for i in range(len(fields))]
    if actual != [expected[k] for k in ("rows", "flagged", *amounts)]:
        raise RuntimeError(f"Staging reconciliation failed for {name}")
    keys = ", ".join(KEYS[name])
    with closing(stmt.executeQuery(
        f"SELECT 1 FROM {relation} GROUP BY {keys} HAVING count(*) > 1 LIMIT 1"
    )) as rs:
        if rs.next():
            raise RuntimeError(f"Duplicate key in {name}")


def load(spark):
    lake = os.getenv("LAKE_URI", "file:///lake").rstrip("/")
    url = f"jdbc:postgresql://{os.environ['DB_HOST']}:{int(os.environ['DB_PORT'])}/{os.environ['DB_NAME']}"
    user, password = os.environ["DB_USER"], os.environ["DB_PASSWORD"]
    schema = "olist_load_" + uuid4().hex
    with closing(connect(spark, url, user, password)) as conn, closing(conn.createStatement()) as stmt:
        # Spark commits each JDBC partition separately. Only expose the new batch
        # after all tables are loaded, keeping dbt view dependencies intact.
        stmt.execute(f"CREATE SCHEMA {schema}")
        try:
            stats = {}
            columns = {}
            for name in KEYS:
                df = spark.read.parquet(f"{lake}/silver/{name}")
                base = df.drop("dq_flags")
                if name == "products":
                    base = base.drop("product_category")
                    if dict(df.dtypes).get("product_category") != "string":
                        raise ValueError("Missing or invalid product category")
                validate_schema(name, base)
                if dict(df.dtypes).get("dq_flags") != "array<string>":
                    raise ValueError(f"Missing or invalid flags for {name}")
                columns[name] = ", ".join(sorted(df.columns))
                stats[name] = metrics(df, MONEY.get(name, ()), count_flags=True)
                if not stats[name]["rows"]:
                    raise ValueError(f"Empty {name} in the full Olist release")
                df.coalesce(2).write.jdbc(url, f"{schema}.{name}", mode="error",
                                          properties={"driver": DRIVER, "user": user, "password": password})
                print(f"[stage] {name} rows={stats[name]['rows']} flagged={stats[name]['flagged']}", flush=True)

            conn.setAutoCommit(False)
            stmt.execute("SET LOCAL lock_timeout = '15s'")
            stmt.execute("SELECT pg_advisory_xact_lock(hashtext('olist_raw_refresh'))")
            stmt.execute("CREATE SCHEMA IF NOT EXISTS olist_raw")
            for name, cols in columns.items():
                target, source = f"olist_raw.{name}", f"{schema}.{name}"
                stmt.execute(f"CREATE TABLE IF NOT EXISTS {target} (LIKE {source})")
                stmt.execute(f"DELETE FROM {target}")
                stmt.execute(f"INSERT INTO {target} ({cols}) SELECT {cols} FROM {source}")
                check_table(stmt, target, name, stats[name])
            conn.commit()
            print("[stage] committed all nine tables", flush=True)
            total = sum(table["rows"] for table in stats.values())
            print(f"OLIST_ROWS {total} {total}", flush=True)
        finally:
            if not conn.getAutoCommit():
                conn.rollback()
                conn.setAutoCommit(True)
            for name in KEYS:
                stmt.execute(f"DROP TABLE IF EXISTS {schema}.{name}")
            stmt.execute(f"DROP SCHEMA {schema}")


if __name__ == "__main__":
    session = (SparkSession.builder.appName("silver-to-postgres")
               .config("spark.sql.session.timeZone", "UTC").getOrCreate())
    try:
        load(session)
    finally:
        session.stop()
