"""Expected counts after loading the pinned Olist CSV release."""

# Counts for the pinned Olist release, after aggregating geolocation by ZIP.
EXPECTED_ROWS = {
    "customers": 99441,
    "sellers": 3095,
    "products": 32951,
    "product_category_name_translation": 71,
    "zip_code_location": 19015,
    "orders": 99441,
    "order_items": 112650,
    "order_payments": 103886,
    "order_reviews": 99224,
}
