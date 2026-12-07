"""Data profiling: a quick, factual summary of a dataset for the agent and the UI."""
from __future__ import annotations

from typing import Any

import duckdb

from insightagent.data.query import format_cell, to_json_value
from insightagent.data.store import Dataset

NUMERIC_PREFIXES = ("TINYINT", "SMALLINT", "INTEGER", "BIGINT", "HUGEINT", "UTINYINT", "USMALLINT",
                    "UINTEGER", "UBIGINT", "FLOAT", "DOUBLE", "DECIMAL", "REAL")
TEMPORAL_PREFIXES = ("DATE", "TIMESTAMP", "TIME")


def column_kind(duck_type: str) -> str:
    t = duck_type.upper()
    if t.startswith(NUMERIC_PREFIXES):
        return "number"
    if t.startswith(TEMPORAL_PREFIXES):
        return "date"
    if t.startswith("BOOLEAN"):
        return "boolean"
    return "text"


def profile_dataset(con: duckdb.DuckDBPyConnection, ds: Dataset, top_k: int = 5) -> dict[str, Any]:
    t = ds.table
    row_count = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
    schema = con.execute(f"DESCRIBE {t}").fetchall()  # (name, type, null, key, default, extra)

    columns: list[dict[str, Any]] = []
    for name, dtype, *_ in schema:
        kind = column_kind(dtype)
        nulls, distinct = con.execute(
            f'SELECT COUNT(*) - COUNT("{name}"), COUNT(DISTINCT "{name}") FROM {t}'
        ).fetchone()
        col: dict[str, Any] = {
            "name": name,
            "type": dtype,
            "kind": kind,
            "nulls": int(nulls),
            "null_pct": round(100.0 * nulls / row_count, 2) if row_count else 0.0,
            "distinct": int(distinct),
        }
        if name in ds.original_columns:
            col["original_name"] = ds.original_columns[name]
        if kind in ("number", "date"):
            mn, mx = con.execute(f'SELECT MIN("{name}"), MAX("{name}") FROM {t}').fetchone()
            col["min"], col["max"] = to_json_value(mn), to_json_value(mx)
        if kind == "number":
            avg, total = con.execute(f'SELECT AVG("{name}"), SUM("{name}") FROM {t}').fetchone()
            col["mean"] = round(float(avg), 4) if avg is not None else None
            col["sum"] = to_json_value(total)
        if kind in ("text", "boolean") or (kind == "number" and distinct <= 12):
            top = con.execute(
                f'SELECT "{name}", COUNT(*) AS n FROM {t} WHERE "{name}" IS NOT NULL '
                f"GROUP BY 1 ORDER BY n DESC, 1 LIMIT {int(top_k)}"
            ).fetchall()
            col["top_values"] = [{"value": to_json_value(v), "count": int(n)} for v, n in top]
        columns.append(col)

    sample = con.execute(f"SELECT * FROM {t} LIMIT 5")
    sample_cols = [d[0] for d in sample.description]
    sample_rows = [[to_json_value(v) for v in r] for r in sample.fetchall()]

    return {
        "dataset_id": ds.id,
        "name": ds.name,
        "table": t,
        "row_count": int(row_count),
        "column_count": len(columns),
        "columns": columns,
        "sample": {"columns": sample_cols, "rows": sample_rows},
    }


def profile_to_text(p: dict[str, Any]) -> str:
    """Compact, LLM-friendly profile."""
    lines = [f"Table `{p['table']}` ({p['name']}): {p['row_count']:,} rows, {p['column_count']} columns.", "Columns:"]
    for c in p["columns"]:
        bits = [f"- {c['name']} [{c['type']}]"]
        if c["nulls"]:
            bits.append(f"nulls={c['nulls']} ({c['null_pct']}%)")
        bits.append(f"distinct={c['distinct']}")
        if "min" in c:
            bits.append(f"range={format_cell(c['min'])}..{format_cell(c['max'])}")
        if c.get("sum") is not None:
            bits.append(f"sum={format_cell(c['sum'])}")
        if c.get("top_values"):
            tv = ", ".join(f"{format_cell(t['value'])}({t['count']})" for t in c["top_values"])
            bits.append(f"top: {tv}")
        lines.append(" ".join(bits))
    s = p["sample"]
    lines.append("Sample rows:")
    lines.append(" | ".join(s["columns"]))
    for r in s["rows"][:3]:
        lines.append(" | ".join(format_cell(v) for v in r))
    return "\n".join(lines)
