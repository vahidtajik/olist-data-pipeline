FROM python:3.11-slim
WORKDIR /project
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && pip check \
    && useradd --uid 10002 --create-home dbt && chown dbt /project
COPY check_lineage.py dbt_project.yml profiles.yml ./
COPY models/ models/
COPY tests/ tests/
COPY macros/ macros/
COPY snapshots/ snapshots/
ENV DBT_PROFILES_DIR=/project DBT_SEND_ANONYMOUS_USAGE_STATS=false
USER dbt
ENTRYPOINT ["dbt"]
CMD ["build"]
