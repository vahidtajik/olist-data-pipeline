import os
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

load_dotenv()

url = URL.create(
    drivername="postgresql+psycopg",
    username=os.getenv("DB_USER"),
    password=os.getenv("DB_PASSWORD"),
    host=os.getenv("DB_HOST"),
    port=int(os.getenv("DB_PORT")),
    database=os.getenv("DB_NAME"),
)
engine = create_engine(url)

RAW = Path("data/raw/olist")


def read(name: str, **kwargs) -> pd.DataFrame:
    return pd.read_csv(RAW / name, **kwargs)


def load(df: pd.DataFrame, table: str) -> None:
    # chunksize + method="multi" = faster batched inserts
    df.to_sql(table, engine, if_exists="append", index=False,
              chunksize=5000, method="multi")
    print(f"{table}: {len(df)} rows loaded")


def zip5(series: pd.Series) -> pd.Series:
    return series.astype(str).str.zfill(5)


def main() -> None:
    # ---- 1. parent tables ----
    customers = read("olist_customers_dataset.csv.gz",
                     dtype={"customer_zip_code_prefix": str})
    customers["customer_zip_code_prefix"] = zip5(customers["customer_zip_code_prefix"])
    load(customers, "customers")

    sellers = read("olist_sellers_dataset.csv.gz",
                   dtype={"seller_zip_code_prefix": str})
    sellers["seller_zip_code_prefix"] = zip5(sellers["seller_zip_code_prefix"])
    load(sellers, "sellers")

    products = read("olist_products_dataset.csv.gz")
    products = products.rename(columns={
        "product_name_lenght": "product_name_length",
        "product_description_lenght": "product_description_length",
    })
    int_cols = ["product_name_length", "product_description_length",
                "product_photos_qty", "product_weight_g", "product_length_cm",
                "product_height_cm", "product_width_cm"]
    products[int_cols] = products[int_cols].astype("Int64")
    load(products, "products")

    translation = read("product_category_name_translation.csv.gz")
    load(translation, "product_category_name_translation")

    geo = read("olist_geolocation_dataset.csv.gz",
               dtype={"geolocation_zip_code_prefix": str})
    zip_loc = (
        geo.groupby("geolocation_zip_code_prefix", as_index=False)
        .agg(latitude=("geolocation_lat", "mean"),
             longitude=("geolocation_lng", "mean"))
        .rename(columns={"geolocation_zip_code_prefix": "zip_code_prefix"})
    )
    zip_loc["zip_code_prefix"] = zip5(zip_loc["zip_code_prefix"])
    load(zip_loc, "zip_code_location")

    # ---- 2. orders ----
    orders = read("olist_orders_dataset.csv.gz")
    date_cols = ["order_purchase_timestamp", "order_approved_at",
                 "order_delivered_carrier_date", "order_delivered_customer_date",
                 "order_estimated_delivery_date"]
    for c in date_cols:
        orders[c] = pd.to_datetime(orders[c])
    load(orders, "orders")

    # ---- 3. child tables ----
    items = read("olist_order_items_dataset.csv.gz")
    items["shipping_limit_date"] = pd.to_datetime(items["shipping_limit_date"])
    load(items, "order_items")

    payments = read("olist_order_payments_dataset.csv.gz")
    load(payments, "order_payments")

    reviews = read("olist_order_reviews_dataset.csv.gz")
    for c in ["review_creation_date", "review_answer_timestamp"]:
        reviews[c] = pd.to_datetime(reviews[c])
    load(reviews, "order_reviews")

    # ---- 4. verify ----
    with engine.connect() as conn:
        for t in ["customers", "sellers", "products",
                  "product_category_name_translation", "zip_code_location",
                  "orders", "order_items", "order_payments", "order_reviews"]:
            n = conn.execute(text(f"SELECT count(*) FROM {t}")).scalar()
            print(f"DB check {t}: {n}")


if __name__ == "__main__":
    main()