select
    order_id,
    customer_id,
    order_status,
    purchase_month,
    order_purchase_timestamp,
    order_approved_at,
    order_delivered_carrier_date,
    order_delivered_customer_date,
    order_estimated_delivery_date,
    dq_flags
from {{ source('silver', 'orders') }}
