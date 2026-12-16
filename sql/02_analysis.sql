-- 1) Monthly revenue: delivered orders only, revenue is item price, freight is separate
SELECT date_trunc('month', o.order_purchase_timestamp)::date AS month,
       count(DISTINCT o.order_id)                            AS orders,
       sum(i.price)                                          AS revenue
FROM orders o
JOIN order_items i ON i.order_id = o.order_id
WHERE o.order_status = 'delivered'
GROUP BY 1
ORDER BY 1;

-- 2) Average delivery time in days by customer state (delivered orders with a date)
SELECT c.customer_state,
       count(*) AS orders,
       round(avg(extract(epoch FROM (o.order_delivered_customer_date
                                     - o.order_purchase_timestamp)) / 86400)::numeric, 1) AS avg_days
FROM orders o
JOIN customers c ON c.customer_id = o.customer_id
WHERE o.order_status = 'delivered'
  AND o.order_delivered_customer_date IS NOT NULL
GROUP BY c.customer_state
ORDER BY avg_days DESC;

-- 3) Repeat-buyer rate using customer_unique_id (the real person)
WITH per_person AS (
    SELECT c.customer_unique_id, count(*) AS n_orders
    FROM orders o
    JOIN customers c ON c.customer_id = o.customer_id
    GROUP BY c.customer_unique_id
)
SELECT count(*)                                                          AS people,
       count(*) FILTER (WHERE n_orders > 1)                              AS repeat_buyers,
       round(100.0 * count(*) FILTER (WHERE n_orders > 1) / count(*), 2) AS repeat_pct
FROM per_person;

-- 4) Top 10 product categories by delivered item revenue, excluding freight (LEFT JOIN because 2 categories lack a translation)
SELECT coalesce(t.product_category_name_english, p.product_category_name, 'unknown') AS category,
       count(*)     AS items_sold,
       sum(i.price) AS revenue
FROM order_items i
JOIN orders o ON o.order_id = i.order_id
JOIN products p ON p.product_id = i.product_id
LEFT JOIN product_category_name_translation t
       ON t.product_category_name = p.product_category_name
WHERE o.order_status = 'delivered'
GROUP BY 1
ORDER BY revenue DESC
LIMIT 10;

-- 5) Orders with more than one review (documents the one-to-many risk)
SELECT count(*) AS orders_with_multiple_reviews
FROM (SELECT order_id FROM order_reviews GROUP BY order_id HAVING count(*) > 1) x;