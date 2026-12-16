select 'customers' as relation_name
where (select count(*) from {{ source('silver', 'customers') }})
    <> (select count(*) from {{ ref('stg_customers') }})
union all
select 'sellers' as relation_name
where (select count(*) from {{ source('silver', 'sellers') }})
    <> (select count(*) from {{ ref('stg_sellers') }})
union all
select 'product_category_name_translation' as relation_name
where (select count(*) from {{ source('silver', 'product_category_name_translation') }})
    <> (select count(*) from {{ ref('stg_product_category_name_translation') }})
union all
select 'products' as relation_name
where (select count(*) from {{ source('silver', 'products') }})
    <> (select count(*) from {{ ref('stg_products') }})
union all
select 'zip_code_location' as relation_name
where (select count(*) from {{ source('silver', 'zip_code_location') }})
    <> (select count(*) from {{ ref('stg_zip_code_location') }})
union all
select 'orders' as relation_name
where (select count(*) from {{ source('silver', 'orders') }})
    <> (select count(*) from {{ ref('stg_orders') }})
union all
select 'order_items' as relation_name
where (select count(*) from {{ source('silver', 'order_items') }})
    <> (select count(*) from {{ ref('stg_order_items') }})
union all
select 'order_payments' as relation_name
where (select count(*) from {{ source('silver', 'order_payments') }})
    <> (select count(*) from {{ ref('stg_order_payments') }})
union all
select 'order_reviews' as relation_name
where (select count(*) from {{ source('silver', 'order_reviews') }})
    <> (select count(*) from {{ ref('stg_order_reviews') }})
