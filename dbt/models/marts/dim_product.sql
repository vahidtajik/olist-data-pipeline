select
    encode(sha256(convert_to('product:' || s.product_id, 'UTF8')), 'hex') as product_key,
    s.*
from {{ ref('stg_products') }} as s
