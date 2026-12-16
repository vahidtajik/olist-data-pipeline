with events as (
    select unnest(array[
        order_purchase_timestamp, order_approved_at, order_delivered_carrier_date,
        order_delivered_customer_date, order_estimated_delivery_date
    ])::date as day
    from {{ ref('stg_orders') }}
    union all
    select shipping_limit_date::date from {{ ref('stg_order_items') }}
    union all
    select review_creation_date::date from {{ ref('stg_order_reviews') }}
    union all
    select review_answer_timestamp::date from {{ ref('stg_order_reviews') }}
), bounds as (
    select min(day) as first_day, max(day) as last_day from events
), calendar as (
    select first_day + offset_days as day
    from bounds
    cross join lateral generate_series(0, last_day - first_day) as s(offset_days)
)
select
    to_char(day, 'YYYYMMDD')::integer as date_key,
    day as calendar_date,
    date_trunc('month', day::timestamp)::date as month_start,
    extract(year from day)::integer as calendar_year,
    extract(quarter from day)::integer as calendar_quarter,
    extract(isodow from day)::integer as iso_weekday
from calendar
