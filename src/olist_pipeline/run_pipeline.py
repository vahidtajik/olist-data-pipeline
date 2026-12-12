import subprocess
import sys

TIMEOUT_SECONDS = 1800  # per step; the slowest step (load_data) takes a few minutes

STEPS = [
    ["src/olist_pipeline/apply_schema.py"],
    ["src/olist_pipeline/load_data.py"],
    ["src/olist_pipeline/migrate_to_mongo.py"],
    ["src/olist_pipeline/ensure_indexes.py"],
    ["-m", "pytest", "tests", "-q"],
    ["src/olist_pipeline/run_queries.py"],
]

for step in STEPS:
    print("\n>>>", " ".join(step), flush=True)
    try:
        result = subprocess.run([sys.executable, *step], timeout=TIMEOUT_SECONDS, check=False)
    except subprocess.TimeoutExpired:
        print(f"TIMEOUT: step '{' '.join(step)}' exceeded {TIMEOUT_SECONDS} seconds", flush=True)
        sys.exit(124)
    if result.returncode != 0:
        sys.exit(result.returncode)