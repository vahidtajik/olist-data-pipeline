# Olist Dataset - Data Notes

## Source
Brazilian E-Commerce Public Dataset by Olist (9 CSV files, stored as .csv.gz in data/raw/olist/).
License: Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International (CC BY-NC-SA 4.0).
License text: https://creativecommons.org/licenses/by-nc-sa/4.0/
Usage: non-commercial portfolio/learning project. Raw data is not redistributed in this repository (excluded via .gitignore).

## orders (olist_orders_dataset)
- Rows: 99,441 | Columns: 8
- Primary key: order_id (0 duplicates)
- Timestamp columns are strings; convert to TIMESTAMP in ETL.
- Nullable: order_approved_at (160), order_delivered_carrier_date (1,783), order_delivered_customer_date (2,965)
- Statuses: delivered, shipped, canceled, unavailable, invoiced, processing, created, approved
- Known inconsistencies (kept as-is): 8 delivered orders without customer delivery date; 6 canceled orders with a customer delivery date.