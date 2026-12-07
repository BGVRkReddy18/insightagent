"""Read-only SQL guard.

Every query the agent writes passes through `check_sql` BEFORE it reaches DuckDB.
This is one of three safety layers:

1. This guard: parses the SQL properly (sqlglot) and allows only a single read query
   over known tables. Writes, DDL, settings, file/URL readers and table functions
   are rejected with a clear message the agent can learn from.
2. The DuckDB connection is opened read-only with external (file/network) access disabled
   and its configuration locked (see data/store.py).
3. Each query has a time limit and a row limit (see data/query.py).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

# sqlglot logs a warning for statements it can't fully parse (e.g. LOAD); the guard rejects them anyway.
logging.getLogger("sqlglot").setLevel(logging.ERROR)

# Functions that could read files/URLs, run nested SQL, or leak environment details.
BLOCKED_FUNCTIONS = {
    "read_csv", "read_csv_auto", "read_parquet", "parquet_scan", "read_json", "read_json_auto",
    "read_json_objects", "read_ndjson", "read_text", "read_blob", "read_xlsx", "glob",
    "query", "query_table", "getenv", "sniff_csv", "parquet_metadata", "parquet_schema",
    "iceberg_scan", "delta_scan", "sqlite_scan", "postgres_scan", "mysql_scan",
    "duckdb_secrets", "duckdb_settings", "duckdb_extensions", "load_extension", "current_setting",
}

# Statement / expression types that are never allowed anywhere in the tree.
BLOCKED_NODES: tuple[type[exp.Expression], ...] = tuple(
    t
    for t in (
        getattr(exp, name, None)
        for name in (
            "Insert", "Update", "Delete", "Merge", "Drop", "Create", "Alter", "AlterTable",
            "TruncateTable", "Command", "Copy", "Pragma", "Set", "Use", "Attach", "Detach",
            "Transaction", "Commit", "Rollback", "Into", "LoadData", "Grant", "Install",
        )
    )
    if isinstance(t, type)
)


class UnsafeSQLError(ValueError):
    """Raised when a query is not a single, safe, read-only SELECT."""


@dataclass(frozen=True)
class CheckedSQL:
    sql: str  # the original text (we run what the agent wrote, after checks)
    tables: tuple[str, ...]


def _function_name(node: exp.Expression) -> str:
    if isinstance(node, exp.Anonymous):
        return str(node.this).lower()
    return (node.sql_name() or "").lower()


def check_sql(sql: str, allowed_tables: set[str]) -> CheckedSQL:
    """Validate `sql`; return it if safe, else raise UnsafeSQLError with a helpful reason."""
    text = (sql or "").strip().rstrip(";").strip()
    if not text:
        raise UnsafeSQLError("Empty query. Write a single SELECT statement.")

    try:
        statements = [s for s in sqlglot.parse(text, read="duckdb") if s is not None]
    except ParseError as e:
        raise UnsafeSQLError(f"SQL syntax error: {str(e).splitlines()[0]}") from e

    if len(statements) != 1:
        raise UnsafeSQLError("Only ONE statement is allowed per query (no ';' chains).")
    tree = statements[0]

    if not isinstance(tree, exp.Query):
        raise UnsafeSQLError(
            f"Only read-only SELECT queries are allowed (got {tree.key.upper()}). "
            "Data cannot be changed."
        )

    for node in tree.walk():
        if isinstance(node, BLOCKED_NODES):
            raise UnsafeSQLError(
                f"Blocked: {node.key.upper()} is not allowed. Only read-only SELECT queries can run."
            )
        if isinstance(node, exp.Func):
            name = _function_name(node)
            if name in BLOCKED_FUNCTIONS or name.startswith(("read_", "duckdb_", "pragma_")):
                raise UnsafeSQLError(f"Blocked function '{name}': reading files, URLs or settings is not allowed.")

    # Every table reference must be a known dataset table or a CTE defined in this query.
    cte_names = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    allowed = {t.lower() for t in allowed_tables}
    used: list[str] = []
    for table in tree.find_all(exp.Table):
        if not isinstance(table.this, exp.Identifier):
            # e.g. FROM 'file.csv' or FROM some_table_function(...)
            raise UnsafeSQLError(
                "Only the dataset tables can be queried (no file paths or table functions). "
                f"Allowed tables: {', '.join(sorted(allowed))}."
            )
        if table.args.get("db") or table.args.get("catalog"):
            raise UnsafeSQLError("Schema/catalog-qualified names are not allowed; use the plain table name.")
        name = table.name.lower()
        if name in cte_names:
            continue
        if name not in allowed:
            raise UnsafeSQLError(
                f"Unknown table '{table.name}'. Allowed tables: {', '.join(sorted(allowed))}."
            )
        used.append(name)

    return CheckedSQL(sql=text, tables=tuple(dict.fromkeys(used)))
