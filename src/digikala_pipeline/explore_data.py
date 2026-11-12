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