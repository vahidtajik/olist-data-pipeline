#!/usr/bin/env bash
# Run beside compare.py on docker-lab. Only the input Bronze volume is shared.
set -euo pipefail
cd "$(dirname "$0")"
test "$(hostname)" = docker-lab
test -f compare.py
test -f requirements.txt
docker image inspect postgres:17 olist-spark:4.1.4 >/dev/null
src=digikala-data-pipeline_lake
docker volume inspect "$src" >/dev/null
id=olist-bench-$(openssl rand -hex 8)
POSTGRES_PASSWORD=$(openssl rand -hex 24)
export POSTGRES_PASSWORD
export PGPASSWORD=$POSTGRES_PASSWORD
docker volume create "$id" >/dev/null
cleanup() {
    rc=$?
    trap - EXIT
    docker rm -fv "$id-pg" "$id-spark" "$id-app" >/dev/null 2>&1 || true
    docker image rm "$id-python" >/dev/null 2>&1 || true
    docker network rm "$id" >/dev/null 2>&1 || true
    docker volume rm "$id" >/dev/null || rc=1
    if [[ -n ${monitor:-} ]]; then
        kill -INT "$monitor" 2>/dev/null || true
        wait "$monitor" || true
    fi
    echo "BENCH finished code=$rc"
    exit "$rc"
}
trap cleanup EXIT
app=$id-python
echo "Preparing Python image for $id"
docker build --progress=plain -t "$app" -f - . <<'BUILD'
FROM python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
BUILD
docker network create --internal "$id" >/dev/null
python3 -u - <<'PY' &
import signal, time
signal.signal(signal.SIGINT, signal.default_int_handler)
start=last=time.monotonic()
worst=0
count=0
try:
    while True:
        time.sleep(1)
        now=time.monotonic()
        gap=now-last
        worst=max(worst,gap)
        if gap>=3:
            print('BENCH gap >=3s',round(now-start,2),round(gap,2))
            count+=1
        last=now
except KeyboardInterrupt:
    print('BENCH intervals >=3s',count,'worst',round(worst,3),'elapsed',round(time.monotonic()-start,2))
PY
monitor=$!
job=(--mount "type=bind,src=$PWD/compare.py,dst=/tmp/compare.py,readonly")
docker run --name "$id-spark" --rm --pull never --network none --hostname localhost \
    --mount "type=volume,src=$src,dst=/bronze-source,readonly,volume-nocopy" \
    --mount "type=volume,src=$id,dst=/lake" "${job[@]}" -e SPARK_LOCAL_IP=127.0.0.1 \
    olist-spark:4.1.4 /opt/spark/bin/spark-submit --master 'local[2]' \
    --conf spark.sql.shuffle.partitions=8 --conf spark.sql.session.timeZone=UTC \
    --conf spark.ui.enabled=false /tmp/compare.py spark
docker run -d --pull never --network "$id" --network-alias pg --name "$id-pg" \
    -e POSTGRES_USER=bench -e POSTGRES_DB=bench -e POSTGRES_PASSWORD postgres:17 >/dev/null
for i in {1..60}; do
    if docker exec "$id-pg" pg_isready -h 127.0.0.1 -U bench -d bench >/dev/null; then break; fi
    sleep 1
done
docker run --rm --name "$id-app" --network "$id" --pull never --user 185:185 \
    --mount "type=volume,src=$id,dst=/lake,readonly" "${job[@]}" \
    -e PGPASSWORD -e PYTHONDONTWRITEBYTECODE=1 --entrypoint python "$app" /tmp/compare.py compare
