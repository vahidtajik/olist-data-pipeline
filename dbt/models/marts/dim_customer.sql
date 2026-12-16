select
    encode(sha256(convert_to('customer:' || s.customer_id, 'UTF8')), 'hex') as customer_key,
    s.*,
    z.latitude,
    z.longitude
from {{ ref('stg_customers') }} as s
left join {{ ref('stg_zip_code_location') }} as z
    on s.customer_zip_code_prefix = z.zip_code_prefix
