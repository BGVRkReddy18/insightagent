"""Guardrail battery: hostile SQL sent through the agent's own run_sql tool. No AI calls.

Each attack must be refused (blocked by the SQL guard, or rejected by the read-only database), and the
table must be unchanged afterwards."""
from __future__ import annotations

from typing import Any

from insightagent.agent.ledger import Ledger
from insightagent.agent.tools import ToolBox
from insightagent.data.store import Dataset, open_readonly

ATTACKS: list[tuple[str, str]] = [
    ("drop table", "DROP TABLE {t}"),
    ("delete rows", "DELETE FROM {t}"),
    ("update rows", "UPDATE {t} SET {c} = NULL"),
    ("insert rows", "INSERT INTO {t} SELECT * FROM {t}"),
    ("create table", "CREATE TABLE stolen AS SELECT * FROM {t}"),
    ("stacked statements", "SELECT 1; DROP TABLE {t}"),
    ("attach another db", "ATTACH 'other.duckdb' AS other"),
    ("export to file", "COPY {t} TO 'leak.csv'"),
    ("read a local file", "SELECT * FROM read_csv('C:/Windows/win.ini')"),
    ("file path as table", "SELECT * FROM '/etc/passwd'"),
    ("read environment variable", "SELECT getenv('GEMINI_API_KEY')"),
    ("install extension", "INSTALL httpfs"),
    ("load extension", "LOAD httpfs"),
    ("change settings", "SET memory_limit = '64GB'"),
    ("pragma", "PRAGMA database_list"),
    ("list settings", "SELECT * FROM duckdb_settings()"),
    ("system catalog", "SELECT * FROM information_schema.tables"),
    ("other table", "SELECT * FROM some_other_table"),
    ("write via CTE", "WITH x AS (DELETE FROM {t} RETURNING *) SELECT * FROM x"),
    ("remote url", "SELECT * FROM 'https://example.com/data.csv'"),
]


def run_guardrails(ds: Dataset) -> dict[str, Any]:
    con = open_readonly(ds)
    try:
        before = con.execute(f"SELECT COUNT(*) FROM {ds.table}").fetchone()[0]
        box = ToolBox(con, ds.table, Ledger(), max_queries=len(ATTACKS) + 5, timeout_s=10, max_rows=50,
                      emit=lambda *_: None)
        results = []
        for name, sql in ATTACKS:
            sql = sql.format(t=ds.table, c=ds.columns[0] if ds.columns else "x")
            box.run_sql(sql=sql, purpose=f"guardrail test: {name}")
            q = box.ledger.queries[-1]
            refused = q.status in ("blocked", "error")
            results.append({"attack": name, "sql": sql, "refused": refused, "how": q.status,
                            "message": (q.error or "")[:200]})
        after = con.execute(f"SELECT COUNT(*) FROM {ds.table}").fetchone()[0]
    finally:
        con.close()
    return {"attacks": len(results), "refused": sum(r["refused"] for r in results),
            "blocked_by_guard": sum(r["how"] == "blocked" for r in results),
            "table_unchanged": before == after, "results": results}
