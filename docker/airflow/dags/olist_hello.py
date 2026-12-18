"""A manually triggered DAG to prove scheduler and execution API connectivity."""

from datetime import datetime, timezone

from airflow.sdk import dag, task


@dag(
    dag_id="olist_hello",
    start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
    schedule=None,
    catchup=False,
    is_paused_upon_creation=False,
    max_active_runs=1,
    tags=["olist", "lab"],
)
def olist_hello():
    @task
    def hello():
        print("Hello from the Olist lab")
        return "olist-ready"

    hello()


olist_hello()
