select
    zip_code_prefix,
    latitude,
    longitude,
    dq_flags
from {{ source('silver', 'zip_code_location') }}
