#!/usr/bin/env bash
# Prepare an extracted Olist release without modifying the source directory.
set -euo pipefail
[[ $# == 1 && -d $1 ]] || { echo "Usage: bash scripts/prepare_data.sh EXTRACTED_CSV_DIRECTORY" >&2; exit 2; }
source_dir=$(cd "$1" && pwd)
cd "$(dirname "$0")/.."
target=data/raw/olist
if [[ -e $target || -L $target ]]; then
    echo "Refusing to overwrite $target. Use a fresh checkout or verify the existing release." >&2
    exit 2
fi
files=(olist_{customers,geolocation,order_items,order_payments,order_reviews,orders,products,sellers}_dataset.csv
       product_category_name_translation.csv)
for file in "${files[@]}"; do
    [[ -f "$source_dir/$file" && -s "$source_dir/$file" ]] || { echo "Missing or empty: $file" >&2; exit 2; }
done
mkdir -p data/raw
work=$(mktemp -d data/raw/.prepare-XXXXXXXXXX)
trap 'rm -rf -- "$work"' EXIT
for file in "${files[@]}"; do
    gzip -nc -- "$source_dir/$file" > "$work/$file.gz"
done
# Allow the non-root app user to read the files through the data mount.
chmod 755 "$work"
chmod 644 "$work"/*.gz
mv -Tn -- "$work" "$target"
[[ ! -d $work ]] || { echo "Destination already exists" >&2; exit 2; }
trap - EXIT
echo "Prepared nine compressed CSVs in $target"
