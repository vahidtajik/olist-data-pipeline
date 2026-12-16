import re
import sys
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from olist_pipeline.config import pg_engine


def queries():
    raw = Path("sql/02_analysis.sql").read_text(encoding="utf-8")
    titles = re.findall(r"^--\s*(\d+\).*)$", raw, flags=re.MULTILINE)
    sql = re.sub(r"--.*", "", raw)
    statements = [q.strip() for q in sql.split(";") if q.strip()]
    return zip(titles, statements, strict=True)


def main():
    load_dotenv(override=True)
    pd.set_option("display.width", 200)
    pd.set_option("display.max_rows", 40)
    with pg_engine().connect() as conn:
        for title, query in queries():
            print("\n== " + title)
            print(pd.read_sql_query(text(query), conn).to_string(index=False))


if __name__ == "__main__":
    main()
