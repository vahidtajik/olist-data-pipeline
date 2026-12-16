select
    o.order_id,
    c.customer_key,
    d.date_key as purchase_date_key,
    o.order_status,
    o.order_purchase_timestamp,
    o.order_approved_at,
    o.order_delivered_carrier_date,
    o.order_delivered_customer_date,
    o.order_estimated_delivery_date,
    o.dq_flags
from {{ ref('stg_orders') }} as o
left join {{ ref('dim_customer') }} as c on o.customer_id = c.customer_id
left join {{ ref('dim_date') }} as d on o.order_purchase_timestamp::date = d.calendar_date
