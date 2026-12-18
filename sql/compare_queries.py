"""Generate a psql transaction for the five fixed, single-statement query pairs."""

import argparse
from pathlib import Path

NAMES = ("monthly", "delivery", "repeat_buyers", "categories", "reviews")


def queries(filename):
    lines = Path(__file__).with_name(filename).read_text(encoding="utf8").splitlines()
    # These two controlled SQL files contain no embedded semicolons.
    sql = "\n".join(line for line in lines if not line.lstrip().startswith("--"))
    parts = [q.strip() for q in sql.split(";") if q.strip()]
    if len(parts) != len(NAMES):
        raise ValueError(f"Unexpected number of statements in {filename}")
    return parts


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", choices=["public", "olist_raw"], default="public")
    source = parser.parse_args().source
    baseline, warehouse = queries("02_analysis.sql"), queries("03_warehouse.sql")
    print(r"\set ON_ERROR_STOP on")
    print("BEGIN ISOLATION LEVEL REPEATABLE READ;")
    for name, original, mart in zip(NAMES, baseline, warehouse, strict=True):
        print(f"""
SET LOCAL search_path TO {source};
CREATE TEMP TABLE expected_{name} ON COMMIT DROP AS {original};
SET LOCAL search_path TO olist_staging_marts;
CREATE TEMP TABLE actual_{name} ON COMMIT DROP AS {mart};
DO $check$
BEGIN
    IF EXISTS (
        (TABLE expected_{name} EXCEPT ALL TABLE actual_{name})
        UNION ALL
        (TABLE actual_{name} EXCEPT ALL TABLE expected_{name})
    ) THEN
        RAISE EXCEPTION 'Phase 1 mismatch: {name}';
    END IF;
END
$check$;
SELECT 'MATCH', '{name}', count(*) FROM actual_{name};
""")
    print("ROLLBACK;")


if __name__ == "__main__":
    main()
