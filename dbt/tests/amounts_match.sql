with src as (
    select sum(price) as prices, sum(freight_value) as freight,
           (select sum(payment_value) from {{ source('silver', 'order_payments') }}) as payments
    from {{ source('silver', 'order_items') }}
), staged as (
    select sum(price) as prices, sum(freight_value) as freight,
           (select sum(payment_value) from {{ ref('stg_order_payments') }}) as payments
    from {{ ref('stg_order_items') }}
)
select * from src
except
select * from staged
