select
    seller_id,
    seller_zip_code_prefix,
    seller_city,
    seller_state,
    dq_flags
from {{ source('silver', 'sellers') }}
