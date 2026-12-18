{{ config(
    materialized='incremental',
    incremental_strategy='delete+insert',
    unique_key=['order_id', 'review_id'],
    on_schema_change='fail',
    post_hook="{{ prune_missing('stg_order_reviews', ['order_id', 'review_id']) }}"
) }}

select
    x.order_id, x.review_id, o.customer_key, d.date_key as review_date_key,
    x.review_score, x.review_creation_date, x.review_answer_timestamp,
    x.dq_flags
from {{ ref('stg_order_reviews') }} as x
left join {{ ref('fact_orders') }} as o on x.order_id = o.order_id
left join {{ ref('dim_date') }} as d on x.review_creation_date::date = d.calendar_date
{{ changed_rows() }}
