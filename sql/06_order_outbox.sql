-- Opt in after the initial schema is installed. Run in one transaction.
CREATE SCHEMA IF NOT EXISTS olist_ops;
CREATE TABLE IF NOT EXISTS olist_ops.order_outbox (
    event_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    published_at timestamptz
);
CREATE INDEX IF NOT EXISTS pending_order_events
    ON olist_ops.order_outbox(event_id) WHERE published_at IS NULL;

CREATE OR REPLACE FUNCTION olist_ops.notify_order_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND NEW IS NOT DISTINCT FROM OLD THEN
        RETURN NULL;
    END IF;
    IF TG_OP = 'DELETE' THEN
        INSERT INTO olist_ops.order_outbox(order_id) VALUES (OLD.order_id);
    ELSE
        IF TG_OP = 'UPDATE' AND NEW.order_id IS DISTINCT FROM OLD.order_id THEN
            INSERT INTO olist_ops.order_outbox(order_id) VALUES (OLD.order_id);
        END IF;
        INSERT INTO olist_ops.order_outbox(order_id) VALUES (NEW.order_id);
    END IF;
    RETURN NULL;
END;
$$;

DO $install$
DECLARE source_table text;
BEGIN
    FOREACH source_table IN ARRAY ARRAY['orders','order_items','order_payments','order_reviews']
    LOOP
        EXECUTE format('CREATE OR REPLACE TRIGGER olist_order_change
            AFTER INSERT OR UPDATE OR DELETE ON public.%I
            FOR EACH ROW EXECUTE FUNCTION olist_ops.notify_order_change()', source_table);
    END LOOP;
END;
$install$;
