-- Every staged business key must occur exactly once in the corresponding mart.
{% set grains = [
    ('customers', 'dim_customer', 'customer_id'),
    ('products', 'dim_product', 'product_id'),
    ('sellers', 'dim_seller', 'seller_id'),
    ('orders', 'fact_orders', 'order_id'),
    ('order_items', 'fact_order_items', 'order_id, order_item_id'),
    ('order_payments', 'fact_payments', 'order_id, payment_sequential'),
    ('order_reviews', 'fact_reviews', 'order_id, review_id')
] %}
{% for src, mart, keys in grains %}
select '{{ mart }}' as failed_model
where exists (
    (select {{ keys }} from {{ ref('stg_' ~ src) }}
     except all select {{ keys }} from {{ ref(mart) }})
    union all
    (select {{ keys }} from {{ ref(mart) }}
     except all select {{ keys }} from {{ ref('stg_' ~ src) }})
)
union all
{% endfor %}
select 'dim_date'
from {{ ref('dim_date') }}
having count(*) = 0 or count(*) <> max(calendar_date) - min(calendar_date) + 1
