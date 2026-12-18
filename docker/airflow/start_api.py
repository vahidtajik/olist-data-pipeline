"""Provide the SimpleAuthManager password before starting the lab API."""

import json
import os
from pathlib import Path

password = os.environ.pop("OLIST_ADMIN_PASSWORD")
if len(password) < 16:
    raise SystemExit("Use a lab admin password with at least 16 characters")
os.umask(0o077)
path = Path(os.environ["AIRFLOW__CORE__SIMPLE_AUTH_MANAGER_PASSWORDS_FILE"])
path.write_text(json.dumps({"olist": password}), encoding="utf8")
os.execvp("airflow", ["airflow", "api-server", "--workers", "1"])
