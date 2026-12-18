#!/usr/bin/env bash
# Disposable GitHub Actions fixture only. Never point this at the lab release.
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true && ${COMPOSE_PROJECT_NAME:-} == olist-ci-* ]]
sql() {
    docker compose exec -T db psql -X -v ON_ERROR_STOP=1 -U olist_ci -d olist_ci -At "$@"
}
build() {
    docker compose --profile dbt run --rm --no-deps -T dbt build </dev/null
}
versions() {
    sql <<'SQL'
set search_path to olist_staging_marts;
select tableoid, xmin, ctid from fact_orders;
select tableoid, xmin, ctid from fact_order_items;
select tableoid, xmin, ctid from fact_reviews;
select tableoid, xmin, ctid from fact_payments;
select count(*) from olist_staging_history.product_history;
SQL
}

python3 sql/compare_queries.py | sql
before=$(versions)
build
after=$(versions)
[[ "$before" == "$after" ]]
echo "No unchanged fact rewritten"

sql <<'SQL'
set search_path to olist_raw;
do $guard$
begin
    if (select count(*) from orders) <> 1 or not exists (select from orders where order_id='o1')
    then raise exception 'Expected the CI order'; end if;
end $guard$;
update orders set order_status='shipped', order_delivered_customer_date=null where order_id='o1';
update products set product_category='corrected' where product_id='p';
update order_items set price=12.00 where order_id='o1';
update order_reviews set review_score=3 where order_id='o1';
insert into order_payments (order_id, payment_sequential, payment_type, payment_installments, payment_value, dq_flags)
values ('o1', 2, 'voucher', 1, 2.00, array[]::text[]);
SQL
build
sql <<'SQL'
set search_path to olist_staging_marts;
do $verify$
begin
    if not exists (select from fact_orders where order_status='shipped' and order_delivered_customer_date is null)
       or not exists (select from fact_order_items where price=12.00)
       or not exists (select from fact_reviews where review_score=3)
       or (select count(*) from fact_payments) <> 2
       or (select count(*) from olist_staging_history.product_history where product_id='p') <> 2
       or not exists (
           select from olist_staging_history.product_history
           where product_id='p' and product_category='books' and dbt_valid_to is not null
       )
    then raise exception 'Incremental correction, insertion or history failed'; end if;
end $verify$;
delete from olist_raw.order_payments where order_id='o1' and payment_sequential=2;
SQL
build
[[ "$(sql -c 'select count(*) from olist_staging_marts.fact_payments')" == 1 ]]
[[ "$(sql -c 'select count(*) from olist_staging_history.product_history')" == 2 ]]
echo "Corrections, late insert, removal and product history verified"
