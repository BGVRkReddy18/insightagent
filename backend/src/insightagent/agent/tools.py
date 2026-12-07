"""The fixed set of tools the agent may use. No arbitrary code execution: only these four.

run_sql       read-only DuckDB query (guarded, time- and row-limited)        -> ledger Q<n>
make_chart    chart from an existing query result (validated columns)        -> ledger C<n>
check_sum     verify that parts add up to a total, using two query results   -> ledger V<n>
final_report  submit the structured report (ends the run)
"""
from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import duckdb

from insightagent.agent.ledger import ChartSpec, CheckRecord, Ledger, QueryRecord
from insightagent.data.query import QueryError, run_query
from insightagent.llm.base import ToolCall, ToolResult, ToolSpec
from insightagent.safety.sql_guard import UnsafeSQLError

CHART_TYPES = ["line", "bar", "horizontal_bar", "stacked_bar", "pie", "scatter"]
FINDING_KINDS = ["insight", "data_quality", "normal_pattern"]
MAX_CHART_POINTS = 400

TOOL_SPECS: list[ToolSpec] = [
    ToolSpec(
        "run_sql",
        "Run ONE read-only DuckDB SELECT query on the dataset table. Returns a query id (Q1, Q2, ...) and the "
        "result rows. Compute every number you will report (totals, % changes, shares, differences) inside SQL. "
        "You may call this several times in one turn to run independent queries together.",
        {"type": "object", "properties": {
            "sql": {"type": "string", "description": "A single DuckDB SELECT (CTEs allowed). No writes."},
            "purpose": {"type": "string", "description": "One short sentence: what this query checks and why."},
        }, "required": ["sql", "purpose"]},
    ),
    ToolSpec(
        "make_chart",
        "Create a chart from an existing successful query result. Columns must exist in that result.",
        {"type": "object", "properties": {
            "query_id": {"type": "string", "description": "e.g. Q3"},
            "chart_type": {"type": "string", "enum": CHART_TYPES},
            "title": {"type": "string"},
            "x": {"type": "string", "description": "Column for the x-axis / categories / pie labels."},
            "y": {"type": "array", "items": {"type": "string"}, "description": "Numeric column(s) to plot."},
            "series": {"type": "string", "description": "Optional: column whose values split the data into "
                                                         "separate lines/stacks (long-format data)."},
            "x_label": {"type": "string"},
            "y_label": {"type": "string"},
        }, "required": ["query_id", "chart_type", "title", "x", "y"]},
    ),
    ToolSpec(
        "check_sum",
        "Verify numbers before reporting: checks that the SUM of a column across all rows of one query result "
        "(the parts) equals the total in another query result. The total query must return exactly ONE row "
        "(filter it to the same period/segment as the parts).",
        {"type": "object", "properties": {
            "description": {"type": "string", "description": "e.g. 'Regional revenue adds up to total March revenue'"},
            "parts_query_id": {"type": "string"},
            "parts_column": {"type": "string"},
            "total_query_id": {"type": "string"},
            "total_column": {"type": "string"},
            "tolerance_pct": {"type": "number", "description": "Allowed relative difference in %, default 0.01"},
        }, "required": ["description", "parts_query_id", "parts_column", "total_query_id", "total_column"]},
    ),
    ToolSpec(
        "final_report",
        "Submit the final report. This ends the analysis. Every number must come from a query result, and every "
        "finding must cite the query ids (and chart ids) it is based on.",
        {"type": "object", "properties": {
            "title": {"type": "string"},
            "summary": {"type": "string", "description": "2-4 sentence executive summary answering the question."},
            "findings": {"type": "array", "items": {"type": "object", "properties": {
                "headline": {"type": "string", "description": "One sentence with the key number."},
                "detail": {"type": "string", "description": "2-3 sentences of explanation."},
                "kind": {"type": "string", "enum": FINDING_KINDS},
                "evidence": {"type": "array", "items": {"type": "string"}, "description": "Query/check ids, e.g. Q2"},
                "chart_ids": {"type": "array", "items": {"type": "string"}},
            }, "required": ["headline", "detail", "kind", "evidence"]}},
            "recommendations": {"type": "array", "items": {"type": "object", "properties": {
                "text": {"type": "string"},
                "evidence": {"type": "array", "items": {"type": "string"}},
            }, "required": ["text"]}},
            "data_quality_notes": {"type": "array", "items": {"type": "string"}},
            "limitations": {"type": "array", "items": {"type": "string"}},
        }, "required": ["title", "summary", "findings"]},
    ),
]


class ToolBox:
    def __init__(self, con: duckdb.DuckDBPyConnection, table: str, ledger: Ledger, *, max_queries: int,
                 timeout_s: float, max_rows: int, emit: Callable[[str, dict[str, Any]], None]):
        self.con, self.table, self.ledger = con, table, ledger
        self.max_queries, self.timeout_s, self.max_rows = max_queries, timeout_s, max_rows
        self.emit = emit
        self.report: dict[str, Any] | None = None

    # ---- dispatch ----
    def execute(self, call: ToolCall) -> ToolResult:
        handler = {"run_sql": self.run_sql, "make_chart": self.make_chart, "check_sum": self.check_sum,
                   "final_report": self.final_report}.get(call.name)
        if handler is None:
            return ToolResult(call.id, call.name, f"Unknown tool '{call.name}'.", is_error=True)
        try:
            text, is_error = handler(**(call.args or {}))
        except TypeError as e:
            text, is_error = f"Bad arguments for {call.name}: {e}", True
        return ToolResult(call.id, call.name, text, is_error=is_error)

    # ---- run_sql ----
    def run_sql(self, sql: str = "", purpose: str = "", **_: Any) -> tuple[str, bool]:
        attempted = len(self.ledger.queries)
        if attempted >= self.max_queries:
            return (f"Query budget used up ({self.max_queries} queries). Call final_report now with what you have.",
                    True)
        qid = self.ledger.next_query_id()
        prev = self.ledger.queries[-1] if self.ledger.queries else None
        self.emit("query", {"id": qid, "sql": sql, "purpose": purpose})
        try:
            r = run_query(self.con, sql, {self.table}, timeout_s=self.timeout_s, max_rows=self.max_rows)
        except UnsafeSQLError as e:
            rec = QueryRecord(qid, sql, purpose, "blocked", error=str(e))
            self.ledger.queries.append(rec)
            self.emit("query_error", {"id": qid, "kind": "blocked", "error": str(e)})
            return f"{qid} BLOCKED by the read-only guard: {e}", True
        except QueryError as e:
            rec = QueryRecord(qid, sql, purpose, "error", error=str(e))
            self.ledger.queries.append(rec)
            self.emit("query_error", {"id": qid, "kind": "error", "error": str(e)})
            return f"{qid} FAILED: {e}\nFix the query and try again.", True

        repair_of = prev.id if prev is not None and not prev.ok and prev.repair_of is None else None
        rec = QueryRecord(qid, r.sql, purpose, "ok", columns=r.columns, rows=r.rows, truncated=r.truncated,
                          elapsed_ms=r.elapsed_ms, repair_of=repair_of)
        self.ledger.queries.append(rec)
        self.emit("query_result", {"id": qid, "columns": r.columns, "rows": r.rows[:50], "row_count": r.row_count,
                                   "truncated": r.truncated, "elapsed_ms": r.elapsed_ms, "repair_of": repair_of})
        note = f"{qid} OK ({r.row_count}{'+' if r.truncated else ''} rows, {r.elapsed_ms} ms)"
        if r.row_count == 0:
            note += " - no rows matched; check your filters."
        return f"{note}\n{r.to_markdown(max_rows=30)}", False

    # ---- make_chart ----
    def make_chart(self, query_id: str = "", chart_type: str = "", title: str = "", x: str = "",
                   y: list[str] | str | None = None, series: str | None = None, x_label: str = "",
                   y_label: str = "", **_: Any) -> tuple[str, bool]:
        q = self.ledger.query(query_id)
        if q is None or not q.ok:
            return f"Cannot chart: {query_id} is not a successful query id.", True
        if chart_type not in CHART_TYPES:
            return f"chart_type must be one of {CHART_TYPES}.", True
        ys = [y] if isinstance(y, str) else list(y or [])
        missing = [c for c in [x, *ys, *([series] if series else [])] if c not in q.columns]
        if missing or not ys:
            return f"Unknown column(s) {missing or 'y'} in {q.id}. Available: {q.columns}.", True
        idx = {c: q.columns.index(c) for c in q.columns}
        for c in ys:
            if not any(isinstance(r[idx[c]], (int, float)) and not isinstance(r[idx[c]], bool) for r in q.rows):
                return f"Column '{c}' in {q.id} is not numeric, so it cannot be plotted on the y-axis.", True
        if chart_type == "pie" and (len(ys) != 1 or len(q.rows) > 12):
            return "Pie charts need exactly one y column and at most 12 slices. Use a bar chart instead.", True
        keep = [x, *ys, *([series] if series else [])]
        data = [{c: r[idx[c]] for c in keep} for r in q.rows[:MAX_CHART_POINTS]]
        cid = f"C{len(self.ledger.charts) + 1}"
        spec = ChartSpec(cid, chart_type, title, q.id, x, ys, series or None, x_label or x,
                         y_label or (ys[0] if len(ys) == 1 else ""), data)
        self.ledger.charts.append(spec)
        self.emit("chart", {"id": cid, "chart_type": chart_type, "title": title, "query_id": q.id, "x": x, "y": ys,
                            "series": series, "x_label": spec.x_label, "y_label": spec.y_label, "data": data})
        return f"{cid} created ({chart_type}, {len(data)} points from {q.id}).", False

    # ---- check_sum ----
    def check_sum(self, description: str = "", parts_query_id: str = "", parts_column: str = "",
                  total_query_id: str = "", total_column: str = "", tolerance_pct: float | None = None,
                  **_: Any) -> tuple[str, bool]:
        pq, tq = self.ledger.query(parts_query_id), self.ledger.query(total_query_id)
        for q, col in ((pq, parts_column), (tq, total_column)):
            if q is None or not q.ok:
                return "check_sum needs ids of successful queries.", True
            if col not in q.columns:
                return f"Column '{col}' not in {q.id}. Available: {q.columns}.", True
            if q.truncated:
                return f"{q.id} was truncated, so its rows cannot be summed reliably. Aggregate more.", True
        assert pq is not None and tq is not None
        if len(tq.rows) != 1:
            return (f"{tq.id} has {len(tq.rows)} rows; the total query must return exactly one row. Run a query "
                    "that returns only the total for the same filter as the parts, then check again."), True
        pi, ti = pq.columns.index(parts_column), tq.columns.index(total_column)
        parts = [r[pi] for r in pq.rows if isinstance(r[pi], (int, float)) and not isinstance(r[pi], bool)]
        totals = [r[ti] for r in tq.rows if isinstance(r[ti], (int, float)) and not isinstance(r[ti], bool)]
        if not parts or not totals:
            return "Columns must contain numbers.", True
        actual, expected = float(sum(parts)), float(totals[0])
        tol = (0.01 if tolerance_pct is None else float(tolerance_pct)) / 100.0
        diff = abs(actual - expected)
        passed = diff <= max(tol * abs(expected), 0.01)
        vid = f"V{len(self.ledger.checks) + 1}"
        detail = (f"sum({pq.id}.{parts_column}) = {actual:,.4f} vs {tq.id}.{total_column} = {expected:,.4f} "
                  f"(difference {diff:,.4f})")
        self.ledger.checks.append(CheckRecord(vid, description, passed, expected, actual, detail,
                                              [pq.id, tq.id]))
        self.emit("check", {"id": vid, "description": description, "passed": passed, "detail": detail})
        verdict = "PASSED" if passed else "FAILED - investigate before reporting (filters, NULLs, duplicates?)"
        return f"{vid} {verdict}: {detail}", False

    # ---- final_report ----
    def final_report(self, **report: Any) -> tuple[str, bool]:
        if not report.get("summary") or not isinstance(report.get("findings"), list):
            return "final_report needs at least 'summary' and a 'findings' list.", True
        self.report = json.loads(json.dumps(report, default=str))  # plain, JSON-safe copy
        return "Report received.", False
