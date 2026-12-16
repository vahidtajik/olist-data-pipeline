FROM python:3.11-slim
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
COPY spark_jobs/*.py ./spark_jobs/
USER olist
CMD ["python", "src/olist_pipeline/run_pipeline.py"]
