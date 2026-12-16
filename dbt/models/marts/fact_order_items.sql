select
    x.order_id, x.order_item_id, o.customer_key, o.purchase_date_key,
    p.product_key, s.seller_key, x.shipping_limit_date, x.price, x.freight_value,
    x.dq_flags
from {{ ref('stg_order_items') }} as x
left join {{ ref('fact_orders') }} as o on x.order_id = o.order_id
left join {{ ref('dim_product') }} as p on x.product_id = p.product_id
left join {{ ref('dim_seller') }} as s on x.seller_id = s.seller_id
