select
    product_category_name,
    product_category_name_english,
    dq_flags
from {{ source('silver', 'product_category_name_translation') }}
