import duckdb
import pandas as pd
import pytest

from insightagent.data.profile import profile_dataset, profile_to_text
from insightagent.data.query import QueryError, run_query
from insightagent.data.store import DatasetError, get_dataset, ingest_file, open_readonly
from insightagent.safety.sql_guard import UnsafeSQLError


def test_ingest_normalises_names(sales_csv):
    ds = ingest_file(sales_csv)
    assert ds.table == "shop_sales"
    assert ds.columns == ["order_id", "order_date", "region", "revenue", "units"]
    assert ds.row_count == 4
    assert ds.original_columns["order_date"] == "Order Date"
    assert get_dataset(ds.id).table == "shop_sales"


def test_ingest_excel(tmp_path):
    p = tmp_path / "book.xlsx"
    pd.DataFrame({"A b": [1, 2], "C": ["x", "y"]}).to_excel(p, index=False)
    ds = ingest_file(p)
    assert ds.columns == ["a_b", "c"] and ds.row_count == 2


def test_rejects_bad_files(tmp_path):
    bad = tmp_path / "x.pdf"
    bad.write_text("hi")
    with pytest.raises(DatasetError):
        ingest_file(bad)
    empty = tmp_path / "e.csv"
    empty.write_text("a,b\n")
    with pytest.raises(DatasetError):
        ingest_file(empty)


def test_query_and_limits(sales_csv):
    ds = ingest_file(sales_csv)
    con = open_readonly(ds)
    r = run_query(con, "SELECT region, SUM(revenue) AS rev FROM shop_sales GROUP BY 1 ORDER BY 1 NULLS LAST",
                  {ds.table})
    assert r.columns == ["region", "rev"]
    assert r.rows[0] == ["North", 150.5]
    r2 = run_query(con, "SELECT * FROM shop_sales", {ds.table}, max_rows=2)
    assert r2.row_count == 2 and r2.truncated
    assert "| order_id |" in r2.to_markdown()


def test_bad_column_gives_repairable_error(sales_csv):
    ds = ingest_file(sales_csv)
    con = open_readonly(ds)
    with pytest.raises(QueryError, match="regon"):
        run_query(con, "SELECT regon FROM shop_sales", {ds.table})


def test_guard_blocks_before_running(sales_csv):
    ds = ingest_file(sales_csv)
    con = open_readonly(ds)
    with pytest.raises(UnsafeSQLError):
        run_query(con, "DELETE FROM shop_sales", {ds.table})


def test_connection_is_truly_readonly(sales_csv):
    """Defence in depth: even if the guard were bypassed, the DB refuses writes and file reads."""
    ds = ingest_file(sales_csv)
    con = open_readonly(ds)
    with pytest.raises(duckdb.Error):
        con.execute("DELETE FROM shop_sales")
    with pytest.raises(duckdb.Error):
        con.execute(f"SELECT * FROM read_csv('{sales_csv.as_posix()}')")
    with pytest.raises(duckdb.Error):
        con.execute("SET enable_external_access = true")


def test_timeout(sales_csv):
    ds = ingest_file(sales_csv)
    con = open_readonly(ds)
    slow = "SELECT COUNT(*) FROM range(100000000) a, range(1000) b"  # range() is a table function -> blocked
    with pytest.raises(UnsafeSQLError):
        run_query(con, slow, {ds.table})
    heavy = ("SELECT COUNT(*) FROM shop_sales a, shop_sales b, shop_sales c, shop_sales d, shop_sales e, "
             "shop_sales f, shop_sales g, shop_sales h, shop_sales i, shop_sales j, shop_sales k, shop_sales l, "
             "shop_sales m, shop_sales n, shop_sales o, shop_sales p")
    with pytest.raises(QueryError, match="longer than"):
        run_query(con, heavy, {ds.table}, timeout_s=0.5)


def test_profile(sales_csv):
    ds = ingest_file(sales_csv)
    p = profile_dataset(open_readonly(ds), ds)
    cols = {c["name"]: c for c in p["columns"]}
    assert p["row_count"] == 4
    assert cols["region"]["nulls"] == 1 and cols["region"]["null_pct"] == 25.0
    assert cols["revenue"]["kind"] == "number" and cols["revenue"]["sum"] == pytest.approx(425.75)
    assert cols["order_date"]["kind"] == "date" and cols["order_date"]["min"] == "2026-01-05"
    text = profile_to_text(p)
    assert "shop_sales" in text and "nulls=1 (25.0%)" in text
