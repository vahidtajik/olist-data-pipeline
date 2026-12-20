#!/usr/bin/env bash
# Full pinned release only. All databases and lake files are disposable.
set -euo pipefail
cd "$(dirname "$0")/.."
shopt -s nullglob
files=(data/raw/olist/*.csv.gz)
[[ ${#files[@]} == 9 ]] || { echo "Expected nine gzipped Olist CSVs" >&2; exit 2; }
gzip -t "${files[@]}"
project="olist-full-$(openssl rand -hex 10)"
export DB_USER=olist DB_NAME=olist MONGO_USER=olist MONGO_DB=olist
DB_PASSWORD=$(openssl rand -hex 24)
MONGO_PASSWORD=$(openssl rand -hex 24)
export DB_PASSWORD MONGO_PASSWORD
export COMPOSE_DISABLE_ENV_FILE=1
dc=(docker compose -p "$project" -f docker-compose.yml
    --profile spark --profile dbt)
echo "PROJECT $project HOST $(hostname)"
df -h /var/lib 2>/dev/null || df -h /
free -m
"${dc[@]}" config --quiet
clock() { cut -d. -f1 /proc/uptime; }
start=$(clock)
uptime
cleanup() {
    rc=$?
    trap - EXIT
    if [[ -n ${sampler:-} ]]; then kill "$sampler" 2>/dev/null || true; fi
    "${dc[@]}" down --volumes --rmi local --timeout 60 || rc=1
    echo "FULL_EXIT $rc elapsed_s=$(($(clock)-start))"
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

sample() {
    local ids=() stats
    mapfile -t ids < <(timeout -k 3 12 docker ps -q --filter "label=com.docker.compose.project=$project")
    (( ${#ids[@]} )) || return 1
    stats=$(timeout -k 3 20 docker stats --no-stream --format '{{.Name}} {{.MemUsage}}' "${ids[@]}") || return 1
    [[ -n $stats ]] || return 1
    awk -v tag="$1" -v t="$(clock)" 'NF {print "RAM",tag,t,$1,$2}' <<< "$stats"
}
stage() {
    local name=$1 begin
    shift
    echo "BEGIN $name"
    begin=$(clock)
    (while sleep 8; do sample "$name" || echo "NO_SAMPLE $name"; done) &
    sampler=$!
    "$@"
    echo "TIME $name $(($(clock)-begin))"
    kill "$sampler" 2>/dev/null || true
    wait "$sampler" 2>/dev/null || true
    sampler=
    sample "after-$name" || echo "NO_SAMPLE after-$name" >&2
}
run() { "${dc[@]}" run --rm --no-deps -T "$@"; }
setup() {
    "${dc[@]}" build app dbt
    if ! docker image inspect olist-spark:4.1.4 >/dev/null 2>&1; then
        "${dc[@]}" build spark
    fi
    "${dc[@]}" up -d --wait --wait-timeout 180 db mongo
}
compare() {
    python3 sql/compare_queries.py | "${dc[@]}" exec -T db psql -XAtq -U "$DB_USER" -d "$DB_NAME" -v ON_ERROR_STOP=1
}
stage setup setup
stage core run app
"${dc[@]}" stop mongo
for job in bronze silver stage; do
    stage "$job" run spark /opt/spark/bin/spark-submit --master 'local[2]' \
        --conf spark.ui.enabled=false --conf spark.sql.shuffle.partitions=8 "/opt/spark/jobs/$job.py"
done
stage warehouse run --entrypoint sh dbt -ec '
    dbt build --vars "full_release: true"
    dbt docs generate --vars "full_release: true"
    python check_lineage.py
'
stage reconcile compare
echo "VERIFIED full release and five query pairs"
