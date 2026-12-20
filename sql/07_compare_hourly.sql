-- Run after draining a fixed replay. Missing, unexpected or changed windows only.
WITH expected AS (
    SELECT date_trunc('hour', o.order_purchase_timestamp) AS window_start,
           count(DISTINCT o.order_id) AS orders, sum(i.price) AS revenue
    FROM public.orders o JOIN public.order_items i USING (order_id)
    WHERE o.order_status = 'delivered'
    GROUP BY 1
)
SELECT window_start, e.orders AS expected_orders, s.orders AS stream_orders,
       e.revenue AS expected_revenue, s.revenue AS stream_revenue
FROM expected e FULL JOIN olist_stream.hourly_sales s USING (window_start)
WHERE (e.orders, e.revenue) IS DISTINCT FROM (s.orders, s.revenue)
ORDER BY window_start;
