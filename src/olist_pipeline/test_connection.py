import sys
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from olist_pipeline.config import pg_engine

if __name__ == "__main__":
    load_dotenv(override=True)
    with pg_engine().connect() as conn:
        print(conn.execute(text("SELECT version()")).scalar_one())
