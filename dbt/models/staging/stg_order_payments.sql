select
    order_id,
    payment_sequential,
    payment_type,
    payment_installments,
    payment_value,
    dq_flags
from {{ source('silver', 'order_payments') }}
