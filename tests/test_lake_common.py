from lake_common import PARTITIONS, TABLES, compare_stats, pg_stats_sql


def test_all_nine_tables_are_listed():
    assert set(TABLES) == {
        "customers", "sellers", "products", "product_category_name_translation",
        "zip_code_location", "orders", "order_items", "order_payments", "order_reviews",
    }


def test_partition_source_is_a_known_timestamp_column():
    for table, part in PARTITIONS.items():
        assert part["source"] in TABLES[table]["times"]


def test_pg_stats_sql_shape():
    sql = pg_stats_sql("order_items", TABLES["order_items"])
    assert sql.startswith("SELECT count(*)::text AS n")
    assert "sum(price)::text AS sum_price" in sql
    assert "to_char(min(shipping_limit_date)" in sql
    assert sql.endswith("FROM order_items")


def test_compare_stats_ignores_decimal_scale_and_none():
    pg = {"n": "3", "sum_price": "1.50", "min_t": "2018-01-01 00:00:00", "sum_x": None}
    lake = {"n": "3", "sum_price": "1.5000", "min_t": "2018-01-01 00:00:00", "sum_x": None}
    assert compare_stats(pg, lake) == []


def test_compare_stats_reports_each_difference():
    pg = {"n": "3", "sum_price": "1.50", "max_t": "2018-01-02 00:00:00", "extra": "x"}
    lake = {"n": "4", "sum_price": "1.50", "max_t": "2018-01-03 00:00:00"}
    problems = compare_stats(pg, lake)
    assert any(p.startswith("n:") for p in problems)
    assert any(p.startswith("max_t:") for p in problems)
    assert any(p.startswith("extra:") for p in problems)
    assert not any(p.startswith("sum_price:") for p in problems)