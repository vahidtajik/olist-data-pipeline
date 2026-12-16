-- Enable only with the full, pinned Olist release.
{{ config(enabled=var('full_release', false)) }}

with per_person as (
    select customer_unique_id, count(*) as n
    from {{ ref('fact_orders') }} join {{ ref('dim_customer') }} using (customer_key)
    group by customer_unique_id
), observed as (
    select count(*) as people, count(*) filter (where n > 1) as repeat_buyers,
           round(100.0 * count(*) filter (where n > 1) / nullif(count(*), 0), 2) as repeat_pct,
           (select sum(price) from {{ ref('fact_order_items') }}
            join {{ ref('fact_orders') }} using (order_id)
            where order_status = 'delivered') as revenue,
           (select sum(payment_value) from {{ ref('fact_payments') }}) as payments
    from per_person
)
select * from observed
except
select 96096, 2997, 3.12, 13221498.11, 16008872.12
