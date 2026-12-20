"""CI only. Fail after the sink commit and before Spark records a successful batch."""

import os

from hourly_sales import run, save_windows, session


def interrupt(frame, batch_id):
    save_windows(frame, batch_id)
    raise RuntimeError("INJECTED_AFTER_WINDOW_COMMIT")


if __name__ == "__main__":
    if os.environ["DB_NAME"] != "olist_ci":
        raise SystemExit("Requires the isolated fixture")
    spark = session()
    try:
        run(spark, available_now=True, sink=interrupt)
    finally:
        spark.stop()
