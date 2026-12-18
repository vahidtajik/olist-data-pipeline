-- Run with search_path set to olist_staging_marts. Same grains as 02_analysis.sql.
SELECT d.month_start AS month, count(DISTINCT o.order_id) AS orders, sum(i.price) AS revenue
FROM fact_orders o
JOIN fact_order_items i USING (order_id)
JOIN dim_date d ON d.date_key = o.purchase_date_key
WHERE o.order_status = 'delivered'
GROUP BY 1 ORDER BY 1;

SELECT c.customer_state, count(*) AS orders,
       round(avg(extract(epoch FROM (o.order_delivered_customer_date
                                     - o.order_purchase_timestamp)) / 86400)::numeric, 1) AS avg_days
FROM fact_orders o
JOIN dim_customer c USING (customer_key)
WHERE o.order_status = 'delivered' AND o.order_delivered_customer_date IS NOT NULL
GROUP BY 1 ORDER BY avg_days DESC;

WITH per_person AS (
    SELECT c.customer_unique_id, count(*) AS n_orders
    FROM fact_orders JOIN dim_customer c USING (customer_key)
    GROUP BY c.customer_unique_id
)
SELECT count(*) AS people, count(*) FILTER (WHERE n_orders > 1) AS repeat_buyers,
       round(100.0 * count(*) FILTER (WHERE n_orders > 1) / count(*), 2) AS repeat_pct
FROM per_person;

SELECT p.product_category AS category, count(*) AS items_sold, sum(i.price) AS revenue
FROM fact_order_items i
JOIN fact_orders o USING (order_id)
JOIN dim_product p ON p.product_key = i.product_key
WHERE o.order_status = 'delivered'
GROUP BY 1 ORDER BY revenue DESC LIMIT 10;

SELECT count(*) AS orders_with_multiple_reviews
FROM (SELECT order_id FROM fact_reviews GROUP BY order_id HAVING count(*) > 1) x;
