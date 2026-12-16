select
    order_id,
    order_item_id,
    product_id,
    seller_id,
    price,
    freight_value,
    shipping_limit_date,
    dq_flags
from {{ source('silver', 'order_items') }}
