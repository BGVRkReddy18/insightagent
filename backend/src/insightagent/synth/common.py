"""Shared pieces for the synthetic dataset generators.

Each generator returns a pandas DataFrame plus a list of planted `Insight`s.
Every fact in the answer key is computed by running a *ground-truth SQL query* on the
generated data (never hand-typed), so the key always matches the data exactly.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

import duckdb
import pandas as pd


@dataclass
class Fact:
    name: str
    sql: str  # ground-truth query; must return exactly one value
    tolerance_pct: float = 1.0  # allowed relative error when scoring (counts use 0)
    value: Any = None
    description: str = ""


@dataclass
class Insight:
    id: str
    title: str
    description: str
    # The agent "found" the insight if its report mentions >= min_keywords of these (case-insensitive).
    keywords: list[str]
    min_keywords: int = 2
    facts: list[Fact] = field(default_factory=list)
    kind: str = "anomaly"  # "anomaly" | "data_quality" | "decoy" (normal pattern that is NOT a problem)


def compute_facts(df: pd.DataFrame, table: str, insights: list[Insight]) -> None:
    con = duckdb.connect()
    con.register(table, df)
    try:
        for ins in insights:
            for f in ins.facts:
                row = con.execute(f.sql).fetchone()
                v = row[0] if row else None
                if hasattr(v, "item"):
                    v = v.item()
                if isinstance(v, float):
                    v = round(v, 4)
                elif v is not None and not isinstance(v, (int, str, bool)):
                    v = str(v)
                f.value = v
    finally:
        con.close()


def answer_key(name: str, table: str, seed: int, df: pd.DataFrame, insights: list[Insight],
               description: str) -> dict[str, Any]:
    compute_facts(df, table, insights)
    return {
        "dataset": name,
        "table": table,
        "seed": seed,
        "rows": int(len(df)),
        "columns": list(df.columns),
        "description": description,
        "insights": [asdict(i) for i in insights],
    }
