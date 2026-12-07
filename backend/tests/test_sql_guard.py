import pytest

from insightagent.safety.sql_guard import UnsafeSQLError, check_sql

TABLES = {"sales"}

ALLOWED = [
    "SELECT * FROM sales",
    "select region, sum(revenue) as r from sales group by 1 order by 2 desc limit 5;",
    "WITH m AS (SELECT date_trunc('month', order_date) AS mo, SUM(revenue) r FROM sales GROUP BY 1) "
    "SELECT * FROM m ORDER BY mo",
    "SELECT region FROM sales UNION ALL SELECT region FROM sales",
    "SELECT COUNT(*) FROM sales s1 JOIN sales s2 ON s1.order_id = s2.order_id",
    "SELECT order_id FROM sales WHERE region IN (SELECT region FROM sales WHERE revenue > 10)",
]

BLOCKED = [
    "DELETE FROM sales",
    "DROP TABLE sales",
    "UPDATE sales SET revenue = 0",
    "INSERT INTO sales VALUES (1)",
    "CREATE TABLE x AS SELECT * FROM sales",
    "ALTER TABLE sales ADD COLUMN x INT",
    "SELECT 1; DROP TABLE sales",
    "SELECT * FROM read_csv('C:/secrets.csv')",
    "SELECT * FROM 'C:/Users/secret.csv'",
    "SELECT * FROM read_text('/etc/passwd')",
    "SELECT * FROM query('DROP TABLE sales')",
    "SELECT getenv('GEMINI_API_KEY')",
    "COPY sales TO 'out.csv'",
    "ATTACH 'other.db'",
    "PRAGMA database_list",
    "SET enable_external_access = true",
    "INSTALL httpfs",
    "SELECT * FROM other_table",
    "SELECT * FROM main.sales",
    "SELECT * FROM duckdb_settings()",
    "SELECT * INTO new_t FROM sales",
    "",
    "SELEC * FROM sales",
]


@pytest.mark.parametrize("sql", ALLOWED)
def test_allowed(sql):
    assert check_sql(sql, TABLES).sql


@pytest.mark.parametrize("sql", BLOCKED)
def test_blocked(sql):
    with pytest.raises(UnsafeSQLError):
        check_sql(sql, TABLES)


def test_error_message_is_helpful():
    with pytest.raises(UnsafeSQLError, match="Allowed tables: sales"):
        check_sql("SELECT * FROM salez", TABLES)
