import sys
from pathlib import Path

import pandas as pd


def profile(file_name: str, key: str) -> None:
    df = pd.read_csv(Path("data/raw/olist") / file_name)
    print("shape:", df.shape)
    print(df.dtypes)
    print("nulls:\n", df.isna().sum())
    print("duplicate keys:", df[key].duplicated().sum())

if __name__ == "__main__":
    profile(sys.argv[1], sys.argv[2])