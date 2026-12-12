import os
import re
import sys
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from olist_pipeline.config import DB_VARS, require_env

load_dotenv(override=True)
require_env(*DB_VARS)
url = URL.create(
    drivername="postgresql+psycopg",
    username=os.getenv("DB_USER"),
    password=os.getenv("DB_PASSWORD"),
    host=os.getenv("DB_HOST"),
    port=int(os.getenv("DB_PORT")),
    database=os.getenv("DB_NAME"),
)
engine = create_engine(url)

raw = Path("sql/02_analysis.sql").read_text(encoding="utf-8")

# Titles: the first comment line before each query (taken before comments are stripped)
titles = re.findall(r"^--\s*(\d+\).*)$", raw, flags=re.MULTILINE)

# Remove all comments so a ';' inside a comment can never split a query
no_comments = re.sub(r"--.*", "", raw)
queries = [q.strip() for q in no_comments.split(";") if q.strip()]

pd.set_option("display.width", 200)
pd.set_option("display.max_rows", 40)

with engine.connect() as conn:
    for i, q in enumerate(queries):
        title = titles[i] if i < len(titles) else f"query {i + 1}"
        print("\n== " + title)
        print(pd.read_sql_query(text(q), conn).to_string(index=False))