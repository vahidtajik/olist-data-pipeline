from pathlib import Path

import pandas as pd

# 1. مسیر فایل دیتاست
file_path = Path("data/raw/olist/olist_orders_dataset.csv.gz")

# 2. خواندن فایل (pandas خودش gzip را تشخیص می‌دهد)
df = pd.read_csv(file_path)

# 3. پنج ردیف اول
print(df.head())

# 4. تعداد ردیف‌ها و ستون‌ها
print(df.shape)

# 5. نام ستون‌ها
print(df.columns)

# 6. نوع داده و اطلاعات ستون‌ها
print("\n--- Data Info ---")
df.info()

# 7. تعداد مقادیر خالی در هر ستون
print("\n--- Missing Values ---")
print(df.isna().sum())

# 8. تعداد order_id تکراری
print("\n--- Duplicate order_id ---")
print(df["order_id"].duplicated().sum())

# 9. توزیع وضعیت سفارش‌ها
print("\n--- Order Status ---")
print(df["order_status"].value_counts())

# 10. سفارش‌های delivered که تاریخ تحویل به مشتری ندارند
print("\n--- Delivered but no customer delivery date ---")
mask = (df["order_status"] == "delivered") & (df["order_delivered_customer_date"].isna())
print(mask.sum())
print(df[mask][["order_id", "order_status", "order_delivered_carrier_date", "order_delivered_customer_date"]])

# 11. سفارش‌هایی که delivered نیستند ولی تاریخ تحویل دارند
print("\n--- Not delivered but has customer delivery date ---")
mask2 = (df["order_status"] != "delivered") & (df["order_delivered_customer_date"].notna())
print(mask2.sum())
print(df[mask2]["order_status"].value_counts())