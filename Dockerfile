FROM python:3.11-slim AS base
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTEST_ADDOPTS="-p no:cacheprovider"
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --uid 10001 --create-home --shell /usr/sbin/nologin olist
COPY pytest.ini .
COPY src/olist_pipeline/*.py ./src/olist_pipeline/
COPY sql/*.sql ./sql/
COPY tests/*.py ./tests/
COPY dbt/check_lineage.py ./dbt/
COPY docker/airflow/task_metrics.py ./docker/airflow/
COPY spark_jobs/*.py ./spark_jobs/
USER olist
FROM base AS sync
USER root
RUN pip install --no-cache-dir --only-binary=:all: confluent-kafka==2.12.0
ENV PYTHONPATH=/app/src
USER olist
CMD ["python", "-m", "olist_pipeline.order_sync", "--help"]

FROM base AS app
CMD ["python", "src/olist_pipeline/run_pipeline.py"]
