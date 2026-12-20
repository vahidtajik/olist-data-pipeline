-- Aggregate totals cannot detect offsetting errors on different items.
select
    coalesce(s.order_id, f.order_id) as order_id,
    coalesce(s.order_item_id, f.order_item_id) as order_item_id
from {{ ref('stg_order_items') }} s
full outer join {{ ref('fact_order_items') }} f using (order_id, order_item_id)
where s.order_id is null or f.order_id is null
   or s.price is distinct from f.price
   or s.freight_value is distinct from f.freight_value
