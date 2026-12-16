select
    encode(sha256(convert_to('seller:' || s.seller_id, 'UTF8')), 'hex') as seller_key,
    s.*,
    z.latitude,
    z.longitude
from {{ ref('stg_sellers') }} as s
left join {{ ref('stg_zip_code_location') }} as z
    on s.seller_zip_code_prefix = z.zip_code_prefix
