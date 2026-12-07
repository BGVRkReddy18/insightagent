"""Score a report against a synthetic dataset's answer key: by code, never by another AI.

Definitions (also printed on the evaluation page):
- insight found:  one report unit (the summary, one finding's headline + detail, or one data-quality note)
                  matches at least `min_keywords` of the insight's keyword patterns. Requiring a single unit
                  stops scattered words ("north" here, "discount" there) from counting.
- key fact hit:   a number in the report equals an answer-key fact within the fact's tolerance (relative %,
                  or the rounding of the written number), or a text fact (e.g. a SKU) appears verbatim.
                  Counted over all facts of the case's target insights.
- false alarm:    a decoy (a normal pattern, e.g. a seasonal December peak) matched by a finding that is
                  NOT marked `normal_pattern`, or by a recommendation.

A keyword preceded by a negation in the same clause ("rather than a discounting issue") does not count.

Known limits: keyword matching can miss paraphrases ("ten-fold") and can still accept a sentence that uses the
right words with a wrong conclusion; a number can match a fact by coincidence when two quantities are close
(e.g. a year-over-year change near the month-over-month one). Results are spot-checked by reading reports.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from insightagent.agent.grounding import extract_numbers

MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december"]


def report_units(report: dict[str, Any] | None) -> list[tuple[str, str]]:
    """(kind, text) pieces of a report that an insight must be found within."""
    if not report:
        return []
    units: list[tuple[str, str]] = [("summary", f"{report.get('title', '')}. {report.get('summary', '')}")]
    for f in report.get("findings", []) or []:
        units.append((f.get("kind", "insight"), f"{f.get('headline', '')}. {f.get('detail', '')}"))
    for n in report.get("data_quality_notes", []) or []:
        units.append(("data_quality", str(n)))
    for r in report.get("recommendations", []) or []:
        units.append(("recommendation", str(r.get("text", "")) if isinstance(r, dict) else str(r)))
    return units


def report_text(report: dict[str, Any] | None) -> str:
    return "\n".join(t for _, t in report_units(report))


NEGATION = re.compile(r"\b(not|no|never|nor|without|rather than|instead of|unrelated to|ruled? out|ruling out|"
                      r"isn't|wasn't|aren't|weren't|doesn't|didn't|excluding)\b", re.IGNORECASE)


def _keyword_hit(kw: str, text: str) -> bool:
    """The pattern occurs at least once without a negation earlier in the same clause
    ("...a volume decline rather than a discounting issue" does not count as naming the discount)."""
    for m in re.finditer(kw, text, flags=re.IGNORECASE):
        clause = re.split(r"[.;:!?]|, but|, while", text[max(0, m.start() - 80):m.start()])[-1]
        if not NEGATION.search(clause):
            return True
    return False


def unit_matches(text: str, keywords: list[str], min_keywords: int) -> bool:
    hits = sum(1 for kw in keywords if _keyword_hit(kw, text))
    return hits >= min(min_keywords, len(keywords))


def insight_found(report: dict[str, Any] | None, insight: dict[str, Any]) -> bool:
    return any(unit_matches(t, insight["keywords"], insight.get("min_keywords", 2))
               for kind, t in report_units(report) if kind != "recommendation")


def is_false_alarm(report: dict[str, Any] | None, decoy: dict[str, Any]) -> bool:
    """The decoy is presented as a problem (anything but a finding marked normal_pattern)."""
    for kind, t in report_units(report):
        if kind in ("normal_pattern", "summary", "data_quality"):
            continue
        if unit_matches(t, decoy["keywords"], decoy.get("min_keywords", 2)):
            return True
    return False


def _date_forms(iso: str) -> list[str]:
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", iso)
    if not m:
        return [iso]
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    name = MONTHS[mo - 1]
    return [iso, f"{name} {d}", f"{d} {name}", f"{name[:3]} {d}", f"{d} {name[:3]}"]


def fact_hit(text: str, value: Any, tolerance_pct: float) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        low = text.lower()
        return any(f.lower() in low for f in _date_forms(value))
    v = abs(float(value))
    if v == 0:
        return False  # "0" is too ambiguous to score
    if float(value).is_integer() and v <= 10:  # small integers are not extracted as numbers
        return re.search(rf"(?<![\d.]){int(v)}(?![\d.])", text) is not None
    for m in extract_numbers(text):
        rounding = 0.5 * 10 ** (-m.decimals) * 1.0001
        candidates = [abs(m.value)]
        for c in candidates:
            if abs(c - v) <= max(v * tolerance_pct / 100.0, rounding):
                return True
    return False


@dataclass
class CaseScore:
    case_id: str
    targets: dict[str, bool] = field(default_factory=dict)  # insight id -> found
    facts: dict[str, bool] = field(default_factory=dict)  # fact name -> hit
    false_alarms: dict[str, bool] = field(default_factory=dict)  # decoy id -> flagged as a problem
    report_present: bool = False
    partial: bool = False

    @property
    def recall(self) -> float:
        return sum(self.targets.values()) / len(self.targets) if self.targets else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "recall": self.recall}


def score_case(case: dict[str, Any], answers: dict[str, Any], report: dict[str, Any] | None) -> CaseScore:
    by_id = {i["id"]: i for i in answers["insights"]}
    text = report_text(report)
    sc = CaseScore(case_id=case["id"], report_present=bool(report), partial=bool(report and report.get("partial")))
    for tid in case.get("targets", []):
        ins = by_id[tid]
        sc.targets[tid] = insight_found(report, ins)
        for f in ins["facts"]:
            sc.facts[f"{tid}.{f['name']}"] = fact_hit(text, f["value"], f.get("tolerance_pct", 1.0))
    for did in case.get("decoys", []):
        sc.false_alarms[did] = is_false_alarm(report, by_id[did])
    return sc
