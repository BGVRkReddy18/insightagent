"""Number grounding: every number written in the report must match a value that a query
actually returned (or the dataset profile). Unmatched numbers are flagged, never hidden.

Matching rules (deliberately simple and transparent):
- A written number n with d decimals matches a ledger value v if |n - v| <= 0.5 * 10^-d,
  i.e. n is v correctly rounded to the precision it was written with.
- "12.5k" / "1.2M" / "3 million" are scaled; "15%" may match 15 or 0.15 in the data.
- Signs are ignored ("fell 41%" vs a value of -41.0).
- Not checked: years (1900-2100), parts of dates, ids such as EL-122 / Q3 / C1, and numbers 0-10
  written as plain integers (counts like "3 days", list numbering) unless they carry a % sign.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any

from insightagent.agent.ledger import Ledger

NUM_RE = re.compile(
    r"(?<![\w.\-/])"                      # not part of an identifier/date/path
    r"([$€£₹]?)\s?"
    r"(-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d+(?:\.\d+)?)"
    r"(\s?(?:%|k|K|M|bn|B|million|billion|thousand)\b|%)?"
    r"(?![\w\-/]|\.\d)"
)
DATE_RE = re.compile(r"\b\d{4}-\d{2}(?:-\d{2})?\b|\b\d{1,2}/\d{1,2}/\d{2,4}\b")
ID_RE = re.compile(r"\b[A-Za-z]{1,5}-?\d+\b")
SCALE = {"k": 1e3, "K": 1e3, "thousand": 1e3, "M": 1e6, "million": 1e6, "B": 1e9, "bn": 1e9, "billion": 1e9}


@dataclass
class NumberMention:
    text: str
    value: float
    decimals: int
    is_percent: bool
    grounded: bool = False
    source: str | None = None  # e.g. "Q3" or "profile"


@dataclass
class GroundingResult:
    checked: int = 0
    grounded: int = 0
    mentions: list[NumberMention] = field(default_factory=list)

    @property
    def rate(self) -> float:
        return 1.0 if self.checked == 0 else self.grounded / self.checked

    @property
    def ungrounded(self) -> list[NumberMention]:
        return [m for m in self.mentions if not m.grounded]


def extract_numbers(text: str) -> list[NumberMention]:
    clean = DATE_RE.sub(" ", text)
    clean = ID_RE.sub(" ", clean)
    out = []
    for m in NUM_RE.finditer(clean):
        _cur, raw, suffix = m.group(1), m.group(2), (m.group(3) or "").strip()
        v = float(raw.replace(",", ""))
        decimals = len(raw.split(".")[1]) if "." in raw else 0
        is_pct = suffix == "%"
        if suffix in SCALE:
            v *= SCALE[suffix]
            decimals -= int(round(math.log10(SCALE[suffix])))  # 273.7k -> rounded to hundreds
        if not is_pct and suffix not in SCALE and decimals == 0:
            if 1900 <= abs(v) <= 2100:
                continue  # probably a year
            if abs(v) <= 10:
                continue  # small counts / list numbers
        out.append(NumberMention(text=m.group(0).strip(), value=v, decimals=decimals, is_percent=is_pct))
    return out


def _numeric_values(rows: list[list[Any]]) -> list[float]:
    vals = []
    for r in rows:
        for v in r:
            if isinstance(v, bool):
                continue
            if isinstance(v, (int, float)) and math.isfinite(v):
                vals.append(float(v))
    return vals


def _matches(m: NumberMention, v: float) -> bool:
    tol = 0.5 * 10 ** (-m.decimals) * 1.0001 + 1e-9  # what rounding to the written precision allows
    candidates = [abs(v), abs(v) * 100] if m.is_percent else [abs(v)]
    return any(abs(abs(m.value) - c) <= tol for c in candidates)


def check_grounding(text: str, ledger: Ledger, profile_values: list[float] | None = None,
                    preferred_ids: list[str] | None = None) -> GroundingResult:
    sources: list[tuple[str, list[float]]] = []
    ok_queries = [q for q in ledger.queries if q.ok]
    preferred = {p.upper() for p in (preferred_ids or [])}
    ok_queries.sort(key=lambda q: 0 if q.id in preferred else 1)
    for q in ok_queries:
        sources.append((q.id, _numeric_values(q.rows)))
    for c in ledger.checks:
        sources.append((c.id, [x for x in (c.expected, c.actual) if x is not None]))
    if profile_values:
        sources.append(("profile", profile_values))

    res = GroundingResult()
    for m in extract_numbers(text):
        res.checked += 1
        for sid, vals in sources:
            if any(_matches(m, v) for v in vals):
                m.grounded, m.source = True, sid
                res.grounded += 1
                break
        res.mentions.append(m)
    return res


def profile_numbers(profile: dict[str, Any]) -> list[float]:
    vals: list[float] = [float(profile.get("row_count", 0)), float(profile.get("column_count", 0))]
    for c in profile.get("columns", []):
        for k in ("nulls", "null_pct", "distinct", "min", "max", "mean", "sum"):
            v = c.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                vals.append(float(v))
        for tv in c.get("top_values", []) or []:
            vals.append(float(tv["count"]))
            if isinstance(tv["value"], (int, float)) and not isinstance(tv["value"], bool):
                vals.append(float(tv["value"]))
    return vals
