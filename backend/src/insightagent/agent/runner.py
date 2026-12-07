"""The agent loop: profile -> plan -> query/check/chart (repeat) -> report -> grounding check.

Hard limits (from settings): max model calls, max queries, max wall-clock seconds.
Every step is emitted as an event (for the live trace) and stored in the RunRecord (for replay).
"""
from __future__ import annotations

import json
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from insightagent.agent.grounding import check_grounding, profile_numbers
from insightagent.agent.ledger import Ledger
from insightagent.agent.prompts import BUDGET_LAST_TURN, NUDGE_FINAL, SYSTEM_PROMPT, first_message, progress_note
from insightagent.agent.tools import FINDING_KINDS, TOOL_SPECS, ToolBox
from insightagent.config import Settings, get_settings
from insightagent.data.profile import profile_dataset, profile_to_text
from insightagent.data.store import Dataset, open_readonly
from insightagent.llm.base import (LLMError, LLMProvider, LLMTurn, QuotaExhaustedError, RunDeadlineError, ToolResult,
                                   Usage)

EventSink = Callable[[dict[str, Any]], None]


@dataclass
class RunStats:
    llm_calls: int = 0
    cached_llm_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    queries: int = 0
    failed_queries: int = 0
    blocked_queries: int = 0
    repaired_queries: int = 0
    charts: int = 0
    checks: int = 0
    checks_failed: int = 0
    seconds: float = 0.0


@dataclass
class RunRecord:
    id: str
    dataset_id: str
    dataset_name: str
    table: str
    question: str
    provider: str
    model: str
    status: str = "running"  # running | completed | partial | failed
    stop_reason: str = ""
    created_at: str = ""
    profile: dict[str, Any] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)
    ledger: dict[str, Any] = field(default_factory=dict)
    report: dict[str, Any] | None = None
    grounding: dict[str, Any] = field(default_factory=dict)
    stats: RunStats = field(default_factory=RunStats)
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def runs_dir(settings: Settings | None = None) -> Path:
    d = (settings or get_settings()).data_dir / "runs"
    d.mkdir(parents=True, exist_ok=True)
    return d


class AnalystAgent:
    def __init__(self, provider: LLMProvider, settings: Settings | None = None, on_event: EventSink | None = None):
        self.provider = provider
        self.s = settings or get_settings()
        self.on_event = on_event

    # ------------------------------------------------------------------ public
    def run(self, ds: Dataset, question: str, run_id: str | None = None) -> RunRecord:
        rec = RunRecord(id=run_id or uuid.uuid4().hex[:12], dataset_id=ds.id, dataset_name=ds.name, table=ds.table,
                        question=question.strip(), provider=self.provider.name, model=self.provider.model,
                        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        self._rec, self._t0, self._seq = rec, time.monotonic(), 0
        self._tools: ToolBox | None = None
        ledger = Ledger()
        con = open_readonly(ds)
        try:
            self._loop(ds, question, ledger, con, rec)
        except QuotaExhaustedError as e:
            self._fail(rec, ledger, str(e), "quota")
        except RunDeadlineError as e:
            rec.stop_reason = "time_budget"
            self.emit("budget_stop", {"reason": str(e)})
        except LLMError as e:
            self._fail(rec, ledger, str(e), "llm_error")
        except Exception as e:  # noqa: BLE001 - never crash the API; record the failure
            self._fail(rec, ledger, f"Internal error: {type(e).__name__}: {e}", "internal_error")
        finally:
            con.close()
        self._finish(rec, ledger)
        return rec

    # ------------------------------------------------------------------ internals
    def emit(self, type_: str, payload: dict[str, Any] | None = None) -> None:
        self._seq += 1
        # payload first, so a payload field can never overwrite the event's own seq/t/type
        ev = {**(payload or {}), "seq": self._seq, "t": round(time.monotonic() - self._t0, 2), "type": type_}
        self._rec.events.append(ev)
        if self.on_event:
            self.on_event(ev)

    def _elapsed(self) -> float:
        return time.monotonic() - self._t0

    def _count(self, turn: LLMTurn, usage: Usage) -> None:
        st = self._rec.stats
        st.llm_calls += 1
        st.cached_llm_calls += int(turn.cached)
        usage.add(turn.usage)
        st.input_tokens, st.output_tokens = usage.input_tokens, usage.output_tokens
        if turn.model and turn.model != self._rec.model:
            self.emit("model_fallback", {"from": self._rec.model, "to": turn.model,
                                         "reason": "The main model was busy or out of free quota; continuing on a backup model."})
            self._rec.model = turn.model
        self.emit("llm_call", {"n": st.llm_calls, "max": self.s.max_llm_calls, "input_tokens": turn.usage.input_tokens,
                               "output_tokens": turn.usage.output_tokens, "cached": turn.cached,
                               "model": turn.model or self._rec.model})

    def _loop(self, ds: Dataset, question: str, ledger: Ledger, con, rec: RunRecord) -> None:
        s = self.s
        self.emit("run_started", {"question": rec.question, "dataset": ds.name, "table": ds.table,
                                  "provider": rec.provider, "model": rec.model,
                                  "budget": {"llm_calls": s.max_llm_calls, "queries": s.max_queries,
                                             "seconds": s.max_run_seconds}})
        profile = profile_dataset(con, ds)
        rec.profile = profile
        self.emit("profile", {"row_count": profile["row_count"], "column_count": profile["column_count"],
                              "columns": [{k: c.get(k) for k in ("name", "type", "kind", "null_pct", "distinct")}
                                          for c in profile["columns"]]})

        tools = ToolBox(con, ds.table, ledger, max_queries=s.max_queries, timeout_s=s.query_timeout_seconds,
                        max_rows=s.query_max_rows, emit=self.emit)
        self._tools = tools
        session = self.provider.start(SYSTEM_PROMPT, TOOL_SPECS)
        session.deadline = self._t0 + s.max_run_seconds
        usage = Usage()
        turn = session.send_user(first_message(question, profile_to_text(profile), s.max_llm_calls, s.max_queries))
        self._count(turn, usage)
        nudged = False

        while True:
            if turn.text:
                self.emit("plan" if rec.stats.llm_calls == 1 else "thought", {"text": turn.text})

            if not turn.tool_calls:
                if nudged or rec.stats.llm_calls >= s.max_llm_calls:
                    rec.stop_reason = "no_report"
                    return
                nudged = True
                turn = session.send_user(NUDGE_FINAL)
                self._count(turn, usage)
                continue

            results: list[ToolResult] = []
            for call in turn.tool_calls:
                if call.name != "final_report":
                    self.emit("tool_call", {"name": call.name, "args": call.args if call.name != "run_sql" else None})
                results.append(tools.execute(call))
            if tools.report is not None:
                rec.stop_reason = "report_submitted"
                return

            # ---- budgets ----
            if self._elapsed() > s.max_run_seconds:
                rec.stop_reason = "time_budget"
                self.emit("budget_stop", {"reason": f"Time limit of {s.max_run_seconds}s reached."})
                return
            if rec.stats.llm_calls >= s.max_llm_calls:
                rec.stop_reason = "llm_budget"
                self.emit("budget_stop", {"reason": f"Model-call limit of {s.max_llm_calls} reached."})
                return
            last_turn = rec.stats.llm_calls == s.max_llm_calls - 1
            results[-1].content += "\n\n" + progress_note(rec.stats.llm_calls, s.max_llm_calls,
                                                           len(ledger.queries), s.max_queries)
            if last_turn:
                results[-1].content += "\n" + BUDGET_LAST_TURN
                self.emit("budget_warning", {"message": "Last model turn: the agent must now write the report."})
            elif rec.stats.llm_calls == s.max_llm_calls - 3:
                self.emit("budget_warning", {"message": "3 model turns left: the agent was told to wrap up."})

            turn = session.send_tool_results(results, final_only=last_turn)
            self._count(turn, usage)

    def _fail(self, rec: RunRecord, ledger: Ledger, message: str, reason: str) -> None:
        rec.error = message
        rec.stop_reason = reason
        self.emit("error", {"message": message})

    def _finish(self, rec: RunRecord, ledger: Ledger) -> None:
        st = rec.stats
        qs = ledger.queries
        st.queries = len(qs)
        st.failed_queries = sum(q.status == "error" for q in qs)
        st.blocked_queries = sum(q.status == "blocked" for q in qs)
        st.repaired_queries = sum(q.repair_of is not None for q in qs)
        st.charts, st.checks = len(ledger.charts), len(ledger.checks)
        st.checks_failed = sum(not c.passed for c in ledger.checks)

        report = self._tools.report if self._tools is not None else None
        if report is not None:
            report = self._validate_report(report, ledger, rec)
            rec.status = "completed"
        elif any(q.ok for q in qs):
            report = self._partial_report(rec, ledger)
            rec.status = "partial"
        else:
            rec.status = "failed"
        rec.report = report
        rec.ledger = ledger.to_dict()
        st.seconds = round(self._elapsed(), 2)
        if report is not None:
            self.emit("report", {"report": report, "grounding": rec.grounding})
        self.emit("done", {"status": rec.status, "stop_reason": rec.stop_reason, "stats": asdict(st),
                           "error": rec.error})
        try:
            (runs_dir(self.s) / f"{rec.id}.json").write_text(json.dumps(rec.to_dict(), default=str), encoding="utf-8")
        except OSError:
            pass

    def _validate_report(self, report: dict[str, Any], ledger: Ledger, rec: RunRecord) -> dict[str, Any]:
        valid = ledger.valid_ids()
        chart_ids = {c.id for c in ledger.charts}
        all_text: list[str] = [report.get("title", ""), report.get("summary", "")]
        findings = []
        for f in report.get("findings") or []:
            if not isinstance(f, dict):
                continue
            ev = [str(e).strip().upper() for e in f.get("evidence") or []]
            ch = [str(c).strip().upper() for c in f.get("chart_ids") or []]
            text = f"{f.get('headline', '')} {f.get('detail', '')}"
            g = check_grounding(text, ledger, profile_numbers(rec.profile), preferred_ids=ev)
            findings.append({
                "headline": f.get("headline", ""), "detail": f.get("detail", ""),
                "kind": f.get("kind") if f.get("kind") in FINDING_KINDS else "insight",
                "evidence": [e for e in ev if e in valid],
                "invalid_evidence": [e for e in ev if e not in valid],
                "chart_ids": [c for c in ch if c in chart_ids],
                "ungrounded_numbers": [m.text for m in g.ungrounded],
            })
            all_text.append(text)
        recs = []
        for r in report.get("recommendations") or []:
            r = r if isinstance(r, dict) else {"text": str(r)}
            ev = [str(e).strip().upper() for e in r.get("evidence") or []]
            recs.append({"text": r.get("text", ""), "evidence": [e for e in ev if e in valid]})
            all_text.append(r.get("text", ""))
        dq = [str(x) for x in report.get("data_quality_notes") or []]
        all_text += dq
        g_all = check_grounding("\n".join(all_text), ledger, profile_numbers(rec.profile))
        rec.grounding = {"checked": g_all.checked, "grounded": g_all.grounded, "rate": round(g_all.rate, 4),
                         "ungrounded": [{"text": m.text} for m in g_all.ungrounded]}
        return {"title": report.get("title") or "Analysis report", "summary": report.get("summary", ""),
                "findings": findings, "recommendations": recs, "data_quality_notes": dq,
                "limitations": [str(x) for x in report.get("limitations") or []], "partial": False}

    def _partial_report(self, rec: RunRecord, ledger: Ledger) -> dict[str, Any]:
        why = {"llm_budget": "it reached the model-call limit", "time_budget": "it reached the time limit",
               "no_report": "the model stopped without writing a report", "quota": "the AI quota ran out",
               "llm_error": "the AI service returned an error"}.get(rec.stop_reason, "it stopped early")
        rec.grounding = {"checked": 0, "grounded": 0, "rate": 1.0, "ungrounded": []}
        return {"title": "Partial analysis (incomplete)",
                "summary": f"The agent did not finish because {why}. The queries it ran are listed in the trace "
                           f"and can be inspected; no conclusions were written.",
                "findings": [], "recommendations": [], "data_quality_notes": [],
                "limitations": ["This run is incomplete; do not treat it as an answer."], "partial": True}


def run_agent(provider: LLMProvider, ds: Dataset, question: str, *, settings: Settings | None = None,
              on_event: EventSink | None = None, run_id: str | None = None) -> RunRecord:
    """Convenience entry point used by the CLI, API and evaluation."""
    return AnalystAgent(provider, settings, on_event).run(ds, question, run_id=run_id)
