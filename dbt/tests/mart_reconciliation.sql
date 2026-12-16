-- Compare independent grains. Joining payments and items directly would multiply both.
{% for layer in ['staging', 'marts'] %}
{% set marts = layer == 'marts' %}
{% set orders = ref('fact_orders') if marts else ref('stg_orders') %}
{% set customers = ref('dim_customer') if marts else ref('stg_customers') %}
{% set items = ref('fact_order_items') if marts else ref('stg_order_items') %}
{% set payments = ref('fact_payments') if marts else ref('stg_order_payments') %}
{% set reviews = ref('fact_reviews') if marts else ref('stg_order_reviews') %}
{% if loop.first %}with{% endif %}
people_{{ layer }} as (
    select customer_unique_id, count(*) as orders
    from {{ orders }} join {{ customers }} using ({{ 'customer_key' if marts else 'customer_id' }})
    group by customer_unique_id
),
metrics_{{ layer }} as (
    select
        count(*) as people,
        count(*) filter (where orders > 1) as repeat_buyers,
        round(100.0 * count(*) filter (where orders > 1) / nullif(count(*), 0), 2) as repeat_pct,
        (select sum(price) from {{ items }} join {{ orders }} using (order_id)
         where order_status = 'delivered') as revenue,
        (select sum(freight_value) from {{ items }}) as freight,
        (select sum(payment_value) from {{ payments }}) as payments,
        (select count(*) from (
            select order_id from {{ reviews }} group by order_id having count(*) > 1
        ) as multi) as multiple_reviews
    from people_{{ layer }}
){% if not loop.last %},{% endif %}
{% endfor %}
select * from metrics_marts
except
select * from metrics_staging
