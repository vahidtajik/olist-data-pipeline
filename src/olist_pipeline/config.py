"""Fail early, with a clear message, when required environment variables are missing."""

import os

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