import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

load_dotenv(override=True)

config = {
    "DB_HOST": os.getenv("DB_HOST"),
    "DB_PORT": os.getenv("DB_PORT"),
    "DB_NAME": os.getenv("DB_NAME"),
    "DB_USER": os.getenv("DB_USER"),
    "DB_PASSWORD": os.getenv("DB_PASSWORD"),
}

missing = [key for key, value in config.items() if not value]
if missing:
    raise ValueError(f"Missing environment variables: {missing}")

url = URL.create(
    drivername="postgresql+psycopg",
    username=config["DB_USER"],
    password=config["DB_PASSWORD"],
    host=config["DB_HOST"],
    port=int(config["DB_PORT"]),
    database=config["DB_NAME"],
)

SQL_FILE = Path("sql/01_create_tables.sql")
DROP_FILE = Path("sql/00_drop.sql")

TABLES = [
    "customers", "sellers", "products", "product_category_name_translation",
    "zip_code_location", "orders", "order_items", "order_payments", "order_reviews",
]


def count_rows(conn) -> int:
    total = 0
    for t in TABLES:
        if conn.execute(text(f"SELECT to_regclass('public.{t}')")).scalar():
            total += conn.execute(text(f"SELECT count(*) FROM {t}")).scalar()
    return total

def main() -> None:
    engine = create_engine(url)

    # Safety lock: refuse to run if the data tables already contain rows
    with engine.connect() as conn:
        rows = count_rows(conn)

    if rows > 0 and "--force" not in sys.argv:
        print(f"STOP: tables contain {rows} rows in total. Running this would delete all data.")
        print("Use --force only if you really want a full reset.")
        return

    sql = SQL_FILE.read_text(encoding="utf-8")

    # engine.begin() = one transaction: commits on success, rolls back on any error
    with engine.begin() as conn:
        if "--force" in sys.argv:
            conn.exec_driver_sql(DROP_FILE.read_text(encoding="utf-8"))
        conn.exec_driver_sql(sql)

    with engine.connect() as conn:
        tables = conn.execute(text(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'public' ORDER BY table_name"
        )).scalars().all()
    print(f"{len(tables)} tables:")
    for name in tables:
        print(" -", name)


if __name__ == "__main__":
    main()