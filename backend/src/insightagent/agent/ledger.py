"""The evidence ledger: every query, chart and check the agent produced in a run.

Report findings cite ledger ids (Q1, Q2, C1, V1...). The grounding check (grounding.py) uses the
ledger to prove that every number in the report came from a query that actually ran.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class QueryRecord:
    id: str  # "Q1"
    sql: str
    purpose: str
    status: str  # "ok" | "error" | "blocked"
    columns: list[str] = field(default_factory=list)
    rows: list[list[Any]] = field(default_factory=list)
    truncated: bool = False
    elapsed_ms: int = 0
    error: str = ""
    repair_of: str | None = None  # id of the failed query this one fixed

    @property
    def ok(self) -> bool:
        return self.status == "ok"


@dataclass
class ChartSpec:
    id: str  # "C1"
    type: str  # line | bar | horizontal_bar | stacked_bar | pie | scatter
    title: str
    query_id: str
    x: str
    y: list[str]
    series: str | None = None  # long-format column to split into series (stacked/multi-line)
    x_label: str = ""
    y_label: str = ""
    data: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class CheckRecord:
    id: str  # "V1"
    description: str
    passed: bool
    expected: float | None
    actual: float | None
    detail: str = ""
    evidence: list[str] = field(default_factory=list)


@dataclass
class Ledger:
    queries: list[QueryRecord] = field(default_factory=list)
    charts: list[ChartSpec] = field(default_factory=list)
    checks: list[CheckRecord] = field(default_factory=list)

    def next_query_id(self) -> str:
        return f"Q{len(self.queries) + 1}"

    def query(self, qid: str) -> QueryRecord | None:
        qid = (qid or "").strip().upper()
        return next((q for q in self.queries if q.id == qid), None)

    def chart(self, cid: str) -> ChartSpec | None:
        cid = (cid or "").strip().upper()
        return next((c for c in self.charts if c.id == cid), None)

    def valid_ids(self) -> set[str]:
        return ({q.id for q in self.queries if q.ok} | {c.id for c in self.charts} | {v.id for v in self.checks})

    def to_dict(self) -> dict[str, Any]:
        return {"queries": [asdict(q) for q in self.queries], "charts": [asdict(c) for c in self.charts],
                "checks": [asdict(v) for v in self.checks]}
