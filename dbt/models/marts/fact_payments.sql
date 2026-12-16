select
    x.order_id, x.payment_sequential, o.customer_key, o.purchase_date_key,
    x.payment_type, x.payment_installments, x.payment_value,
    x.dq_flags
from {{ ref('stg_order_payments') }} as x
left join {{ ref('fact_orders') }} as o on x.order_id = o.order_id
