"""Fail early, with a clear message, when required environment variables are missing."""

import os

from sqlalchemy import create_engine
from sqlalchemy.engine import URL

DB_VARS = ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD")
MONGO_VARS = ("MONGO_HOST", "MONGO_PORT", "MONGO_DB", "MONGO_USER", "MONGO_PASSWORD")


def missing_env(names):
    """Return the names that are unset or empty. Values are never read out."""
    return [name for name in names if not os.getenv(name)]


def require_env(*names):
    missing = missing_env(names)
    if missing:
        raise SystemExit(
            "Missing environment variables: "
            + ", ".join(missing)
            + ". Copy .env.example to .env and fill them in (or set them in Docker Compose)."
        )

def pg_engine():
    """Call load_dotenv at the entry point before using this factory."""
    require_env(*DB_VARS)
    try:
        port = int(os.environ["DB_PORT"])
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError:
        raise SystemExit("DB_PORT must be an integer between 1 and 65535.") from None
    url = URL.create(
        "postgresql+psycopg",
        username=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        host=os.environ["DB_HOST"],
        port=port,
        database=os.environ["DB_NAME"],
    )
    return create_engine(url, connect_args={"options": "-csearch_path=public"})
