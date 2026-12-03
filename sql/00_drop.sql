-- Dev-only reset: drops everything so the script can be re-run.
-- Children first, parents last (foreign keys).
DROP TABLE IF EXISTS order_reviews;
DROP TABLE IF EXISTS order_payments;
DROP TABLE IF EXISTS order_items;
DROP TABLE IF EXISTS orders;
DROP TABLE IF EXISTS zip_code_location;
DROP TABLE IF EXISTS product_category_name_translation;
DROP TABLE IF EXISTS products;
DROP TABLE IF EXISTS sellers;
DROP TABLE IF EXISTS customers;
