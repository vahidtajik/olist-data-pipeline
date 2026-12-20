CREATE SCHEMA IF NOT EXISTS olist_ops;
CREATE TABLE IF NOT EXISTS olist_ops.pipeline_task_metrics (
    run_id text NOT NULL,
    task_id text NOT NULL,
    attempt integer NOT NULL CHECK (attempt > 0),
    purchase_month date NOT NULL,
    started_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    status text NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'success', 'failed')),
    duration_ms bigint CHECK (duration_ms >= 0),
    rows_in bigint CHECK (rows_in >= 0),
    rows_out bigint CHECK (rows_out >= 0),
    PRIMARY KEY (run_id, task_id, attempt),
    CHECK ((status = 'running') = (duration_ms IS NULL)),
    CHECK (status = 'success' OR (rows_in IS NULL AND rows_out IS NULL))
);
