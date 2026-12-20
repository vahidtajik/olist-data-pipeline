#!/usr/bin/env bash
# A dedicated project: never inject a sink failure into an existing lab.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ ${GITHUB_ACTIONS:-} == true && ${COMPOSE_PROJECT_NAME:-} =~ ^olist-stream-ci-[0-9]+-[0-9]+$ ]]
export DB_NAME=olist_ci DB_USER=olist_ci MONGO_DB=unused MONGO_USER=unused
DB_PASSWORD=$(openssl rand -hex 24)
MONGO_PASSWORD=$(openssl rand -hex 24)
export DB_PASSWORD MONGO_PASSWORD
dc=(docker compose -f docker-compose.yml -f compose.streaming.yaml --profile kafka --profile spark)
sql() {
    "${dc[@]}" exec -T db psql -XAtq -U olist_ci -d olist_ci -v ON_ERROR_STOP=1 "$@"
}
topic=olist.orders.lifecycle.v1
send() {
    "${dc[@]}" exec -T kafka /opt/kafka/bin/kafka-console-producer.sh --bootstrap-server kafka:9092 \
        --topic "$topic" --sync --reader-property parse.key=true --reader-property 'key.separator=|'
}
event() {
    local key kind=${3:-created}
    key=$(printf '%032d' "$1")
    printf '%s|{"schema_version":1,"order_id":"%s","event_type":"%s","occurred_at":"2018-01-01T%s:00","event_id":"%s:%s"}\n' \
        "$key" "$key" "$kind" "$2" "$key" "$kind"
}
report() {
    sql -c "select to_char(window_start,'HH24:MI'),orders,revenue from olist_stream.hourly_sales order by 1"
}
failure_log=$(mktemp)
cleanup() {
    code=$?
    trap - EXIT
    rm -f "$failure_log"
    "${dc[@]}" down --volumes --timeout 60 || code=1
    exit "$code"
}
"${dc[@]}" config --quiet
trap cleanup EXIT
"${dc[@]}" build spark
"${dc[@]}" up -d --wait --wait-timeout 240 db kafka
bash docker/kafka/topics.sh
sql < sql/01_create_tables.sql
sql <<'SQL'
INSERT INTO customers VALUES ('c','u','01234','Santos','SP');
INSERT INTO sellers VALUES ('s','01234','Santos','SP');
INSERT INTO products(product_id) VALUES ('p');
INSERT INTO orders(order_id,customer_id,order_status,order_purchase_timestamp,order_estimated_delivery_date)
SELECT lpad(n::text,32,'0'),'c',status,date '2018-01-01'+t::time,'2018-01-07'
FROM (VALUES (1,'delivered','10:00'),(2,'delivered','10:59'),(3,'delivered','11:00'),
             (4,'delivered','14:00'),(5,'delivered','10:15'),(6,'canceled','10:10')) v(n,status,t);
INSERT INTO order_items
SELECT lpad(n::text,32,'0'),item,'p','s','2018-01-03',price,9.99
FROM (VALUES (1,1,10.25),(1,2,2.10),(2,1,0.55),(3,1,5.00),(4,1,6.00),(5,1,90.00),(6,1,80.00)) v(n,item,price);
SQL
{ event 1 10:00; event 1 10:01 approved; event 6 10:10; event 3 11:00; } | send
if bash docker/kafka/stream.sh --ci-interrupt >"$failure_log" 2>&1; then
    echo "Expected injected failure" >&2
    exit 1
fi
grep -q INJECTED_AFTER_WINDOW_COMMIT "$failure_log" || { tail -80 "$failure_log"; exit 1; }
[[ $(report) == $'10:00|1|12.35\n11:00|1|5.00' ]]
echo "VERIFIED post-commit failure, two items counted as one order, no canceled orders"
prior=$(sql -c "select xmin from olist_stream.hourly_sales where window_start='2018-01-01 11:00'")
# Replay the failed batch, plus a duplicate and a late-but-eligible purchase in the first window.
{ event 1 10:00; event 2 10:59; event 4 14:00; } | send
bash docker/kafka/stream.sh --available-now
[[ $(report) == $'10:00|2|12.90\n11:00|1|5.00\n14:00|1|6.00' ]]
[[ $(sql -c "select xmin from olist_stream.hourly_sales where window_start='2018-01-01 11:00'") == "$prior" ]]
echo "VERIFIED restart, idempotent retry and exact window totals"
# Watermark is now 12:00. Do not reopen the 10:00 window for a new order.
event 5 10:15 | send
bash docker/kafka/stream.sh --available-now
report
[[ $(report) == $'10:00|2|12.90\n11:00|1|5.00\n14:00|1|6.00' ]]
echo "VERIFIED expired window stayed closed after a second restart"
difference=$(sql < sql/07_compare_hourly.sql)
echo "Hourly SQL difference: $difference"
[[ "$difference" == '2018-01-01 10:00:00|3|2|102.90|12.90' ]]
echo "VERIFIED only the intentionally expired order is missing from hourly totals"
