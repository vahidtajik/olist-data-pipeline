#!/usr/bin/env bash
set -euo pipefail
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
mkdir -p "$work/repo/scripts" "$work/source files"
cp scripts/prepare_data.sh "$work/repo/scripts/"
cd "$work"
src='source files'
target=repo/data/raw/olist
prepare() { bash repo/scripts/prepare_data.sh "$src"; }
for table in customers geolocation order_items order_payments order_reviews orders products sellers; do
    printf 'id\n%s\n' "$table" > "$src/olist_${table}_dataset.csv"
done
printf 'ignore\n' > "$src/extra.csv"
if prepare; then exit 1; fi
test ! -e "$target"
translation="$src/product_category_name_translation.csv"
touch "$translation"
if prepare; then exit 1; fi
test ! -e "$target"
printf 'name,translation\r\na,b\r\n' > "$translation"
prepare
files=("$target"/*.gz)
test "${#files[@]}" -eq 9
for file in "${files[@]}"; do
    gzip -dc "$file" | cmp "$src/$(basename "$file" .gz)" -
done
printf 'changed\n' > "$translation"
if prepare; then exit 1; fi
gzip -dc "$target/product_category_name_translation.csv.gz" | cmp - <(printf 'name,translation\r\na,b\r\n')
echo "Verified file selection, byte preservation and overwrite protection"
