-- Require exactly one matching open version for each current product.
with active as (
    select product_id, product_category from {{ ref('product_history') }}
    where dbt_valid_to is null
), current_products as (
    select product_id, product_category from {{ ref('stg_products') }}
)
(select * from active except all select * from current_products)
union all
(select * from current_products except all select * from active)
