"""Run a checked, read-only query with a time limit and a row limit."""
from __future__ import annotations

import datetime as dt
import decimal
import math
import threading
import time
from dataclasses import dataclass, field
from typing import Any

import duckdb

from insightagent.safety.sql_guard import UnsafeSQLError, check_sql


class QueryError(RuntimeError):
    """The query was safe but failed to run (bad column name, type error, timeout...)."""


@dataclass
class QueryResult:
    sql: str
    columns: list[str]
    rows: list[list[Any]]
    truncated: bool  # True if more rows existed than were returned
    elapsed_ms: int
    tables: list[str] = field(default_factory=list)

    @property
    def row_count(self) -> int:
        return len(self.rows)

    def to_markdown(self, max_rows: int = 40) -> str:
        """Compact table for the LLM to read."""
        if not self.columns:
            return "(no columns)"
        head = "| " + " | ".join(self.columns) + " |"
        sep = "|" + "---|" * len(self.columns)
        body = ["| " + " | ".join(format_cell(v) for v in r) + " |" for r in self.rows[:max_rows]]
        more = ""
        if len(self.rows) > max_rows or self.truncated:
            more = f"\n({len(self.rows)}{'+' if self.truncated else ''} rows; showing first {min(max_rows, len(self.rows))})"
        return "\n".join([head, sep, *body]) + more


def to_json_value(v: Any) -> Any:
    if v is None or isinstance(v, (bool, int, str)):
        return v
    if isinstance(v, float):
        return None if (math.isnan(v) or math.isinf(v)) else v
    if isinstance(v, decimal.Decimal):
        return float(v)
    if isinstance(v, (dt.datetime, dt.date, dt.time)):
        return v.isoformat()
    if isinstance(v, dt.timedelta):
        return v.total_seconds()
    if hasattr(v, "item"):  # numpy scalars
        return to_json_value(v.item())
    return str(v)


def format_cell(v: Any) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, float):
        if v.is_integer() and abs(v) < 1e15:
            return str(int(v))
        return f"{v:.6g}" if abs(v) >= 1e6 or abs(v) < 1e-3 else f"{round(v, 4)}"
    return str(v)


def run_query(con: duckdb.DuckDBPyConnection, sql: str, allowed_tables: set[str], *,
              timeout_s: float = 10.0, max_rows: int = 500) -> QueryResult:
    """Check `sql` with the guard, run it, and return at most `max_rows` rows.

    Raises UnsafeSQLError (blocked) or QueryError (failed to run).
    """
    checked = check_sql(sql, allowed_tables)  # may raise UnsafeSQLError

    timed_out = threading.Event()

    def _interrupt() -> None:
        timed_out.set()
        try:
            con.interrupt()
        except Exception:  # noqa: BLE001
            pass

    timer = threading.Timer(timeout_s, _interrupt)
    start = time.perf_counter()
    timer.start()
    try:
        cur = con.execute(checked.sql)
        columns = [d[0] for d in (cur.description or [])]
        raw = cur.fetchmany(max_rows + 1)
    except duckdb.Error as e:
        if timed_out.is_set():
            raise QueryError(f"Query took longer than {timeout_s:.0f}s and was stopped. Try aggregating more.") from e
        raise QueryError(_clean_error(e)) from e
    finally:
        timer.cancel()
    elapsed_ms = int((time.perf_counter() - start) * 1000)

    truncated = len(raw) > max_rows
    rows = [[to_json_value(v) for v in r] for r in raw[:max_rows]]
    return QueryResult(sql=checked.sql, columns=columns, rows=rows, truncated=truncated,
                       elapsed_ms=elapsed_ms, tables=list(checked.tables))


def _clean_error(e: Exception) -> str:
    """DuckDB errors can be long; keep the useful first lines (incl. 'Did you mean ...')."""
    lines = [ln for ln in str(e).splitlines() if ln.strip()]
    return " ".join(lines[:3])[:500]


__all__ = ["QueryResult", "QueryError", "UnsafeSQLError", "run_query", "to_json_value", "format_cell"]
