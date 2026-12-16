"""Create a fresh schema or validate the existing tables without deleting data."""

import argparse
import sys
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from olist_pipeline.config import pg_engine
from olist_pipeline.dataset import EXPECTED_ROWS

SQL_FILE = Path("sql/01_create_tables.sql")
DROP_FILE = Path("sql/00_drop.sql")


def schema_signature(conn, namespace):
    # Each schema is first on its own search path so FK names render alike.
    rows = conn.execute(text("""
        SELECT c.relname,
          ARRAY(SELECT ROW(a.attname, format_type(a.atttypid, a.atttypmod), a.attnotnull)::text
                FROM pg_attribute a WHERE a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped
                ORDER BY a.attnum),
          ARRAY(SELECT pg_get_constraintdef(k.oid) FROM pg_constraint k
                WHERE k.conrelid=c.oid AND k.contype IN ('p','f','c') ORDER BY 1)
        FROM pg_class c
        WHERE c.relkind='r'
          AND c.relnamespace = CASE WHEN :namespace = 'pg_temp' THEN pg_my_temp_schema()
                                    ELSE 'public'::regnamespace::oid END
    """), {"namespace": namespace})
    return {name: (cols, constraints) for name, cols, constraints in rows if name in EXPECTED_ROWS}


def apply(conn, force=False):
    ddl = SQL_FILE.read_text(encoding="utf-8")
    if force:
        conn.exec_driver_sql(DROP_FILE.read_text(encoding="utf-8"))
    existing = schema_signature(conn, "public")
    if not existing:
        conn.exec_driver_sql(ddl)
        print("Created Olist schema.")
        return
    missing = EXPECTED_ROWS.keys() - existing.keys()
    if missing:
        raise SystemExit("STOP: incomplete schema. Missing: " + ", ".join(sorted(missing)))

    # Build a reference from the same DDL in a temporary namespace. Roll back
    # the savepoint to discard it before leaving this transaction.
    savepoint = conn.begin_nested()
    try:
        conn.exec_driver_sql("SET LOCAL search_path TO pg_temp")
        conn.exec_driver_sql(ddl)
        reference = schema_signature(conn, "pg_temp")
    finally:
        savepoint.rollback()
    changed = [t for t in EXPECTED_ROWS if existing[t] != reference.get(t)]
    if changed:
        raise SystemExit("STOP: schema mismatch: " + ", ".join(changed))
    print("SKIP: existing Olist columns and constraints match.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true", help="Drop and recreate Olist tables")
    args = parser.parse_args()
    load_dotenv(override=True)
    with pg_engine().begin() as conn:
        apply(conn, args.force)


if __name__ == "__main__":
    main()
