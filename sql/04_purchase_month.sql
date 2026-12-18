-- Run with psql -v month=YYYY-MM. Rebuild only this reporting month.
BEGIN;
SET LOCAL search_path TO olist_staging_marts;
CREATE TABLE IF NOT EXISTS monthly_sales (
    purchase_month date PRIMARY KEY,
    orders bigint NOT NULL,
    revenue numeric NOT NULL
);
DELETE FROM monthly_sales WHERE purchase_month = (:'month' || '-01')::date;
INSERT INTO monthly_sales
SELECT d.month_start, count(DISTINCT o.order_id), sum(i.price)
FROM fact_orders o
JOIN fact_order_items i USING (order_id)
JOIN dim_date d ON d.date_key = o.purchase_date_key
WHERE o.order_status = 'delivered' AND d.month_start = (:'month' || '-01')::date
GROUP BY d.month_start;
SELECT * FROM monthly_sales WHERE purchase_month = (:'month' || '-01')::date;
COMMIT;
