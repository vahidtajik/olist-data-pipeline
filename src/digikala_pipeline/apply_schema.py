import os
from pathlib import Path
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

load_dotenv()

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


def main() -> None:
    sql = SQL_FILE.read_text(encoding="utf-8")
    engine = create_engine(url)

    # engine.begin() = one transaction: commits on success, rolls back on any error
    with engine.begin() as conn:
        conn.exec_driver_sql(sql)

    with engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'public' ORDER BY table_name"
        )).scalars().all()
    print(f"{len(rows)} tables:")
    for name in rows:
        print(" -", name)


if __name__ == "__main__":
    main()