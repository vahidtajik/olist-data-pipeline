#!/usr/bin/env bash
# Exercise control flow without a daemon or a real release.
set -euo pipefail
root=$(mktemp -d)
trap 'rm -rf -- "$root"' EXIT
mkdir -p "$root/scripts" "$root/data/raw/olist"
cp scripts/full_run.sh "$root/scripts/"
cd "$root"
export PATH="$root:$PATH"
cat > docker <<'SH'
#!/usr/bin/env bash
echo "$*" >> calls
case "$*" in
    ps*) exit 1 ;; # Simulate an unavailable metrics endpoint.
    *" run "*" app") exit "${APP_STATUS:-0}" ;;
    *" exec "*) cat >/dev/null ;;
esac
SH
chmod +x docker
[[ $(command -v docker) == "$root/docker" ]]
# The comparison generator is outside the scope of this control-flow test.
for tool in python3 free uptime; do
    printf '#!/usr/bin/env bash\nexit 0\n' > "$tool"
    chmod +x "$tool"
done
if bash scripts/full_run.sh > missing.log 2>&1; then exit 1; fi
test ! -f calls
for i in {1..9}; do gzip -c </dev/null > "data/raw/olist/$i.csv.gz"; done
if APP_STATUS=42 bash scripts/full_run.sh > failed.log 2>&1; then exit 1; fi
grep -q '^FULL_EXIT 42 ' failed.log || { cat failed.log; exit 1; }
grep -q ' down --volumes ' calls
if grep -q 'spark-submit' calls; then exit 1; fi
bash scripts/full_run.sh > success.log 2>&1 || { cat success.log; exit 1; }
grep -q 'NO_SAMPLE after-setup' success.log
grep -q '^FULL_EXIT 0 ' success.log
test "$(grep -c 'spark-submit' calls)" = 3
test "$(grep -c ' down --volumes ' calls)" = 2
