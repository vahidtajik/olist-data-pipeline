import subprocess
import sys

STEPS = [
    ["src/digikala_pipeline/apply_schema.py"],
    ["src/digikala_pipeline/load_data.py"],
    ["-m", "pytest", "tests", "-q"],
    ["src/digikala_pipeline/run_queries.py"],
]

for step in STEPS:
    print("\n>>>", " ".join(step), flush=True)
    result = subprocess.run([sys.executable, *step])
    if result.returncode != 0:
        sys.exit(result.returncode)