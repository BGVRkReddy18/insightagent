"""No-tools baseline: the same model sees the data profile and a sample of rows, then writes the report
in ONE call. It cannot run queries, so it shows what the agent's tools add."""
from __future__ import annotations

import time
from typing import Any

from insightagent.agent.grounding import check_grounding, profile_numbers
from insightagent.agent.ledger import Ledger
from insightagent.agent.tools import TOOL_SPECS
from insightagent.data.profile import profile_dataset, profile_to_text
from insightagent.data.store import Dataset, open_readonly
from insightagent.llm.base import LLMError, LLMProvider, QuotaExhaustedError

SAMPLE_ROWS = 60

BASELINE_SYSTEM = (
    "You are a careful data analyst. You cannot run queries: you only see a profile of the table and a random "
    "sample of rows. Answer the user's question as well as you can from that, and say what you are unsure of. "
    "Deliver the answer by calling final_report exactly once."
)


def run_baseline(provider: LLMProvider, ds: Dataset, question: str) -> dict[str, Any]:
    t0 = time.monotonic()
    con = open_readonly(ds)
    try:
        prof = profile_dataset(con, ds)
        cur = con.execute(f"SELECT * FROM {ds.table} USING SAMPLE {SAMPLE_ROWS} ROWS (reservoir, 42)")
        cols = [d[0] for d in cur.description]
        rows = [list(r) for r in cur.fetchall()]
    finally:
        con.close()

    sample = "\n".join([" | ".join(cols)] + [" | ".join("" if v is None else str(v) for v in r) for r in rows])
    msg = (f"Question: {question}\n\nTable profile:\n{profile_to_text(prof)}\n\n"
           f"Random sample of {len(rows)} rows:\n{sample}")
    final_spec = [t for t in TOOL_SPECS if t.name == "final_report"]
    out: dict[str, Any] = {"status": "completed", "error": "", "report": None, "model": provider.model,
                           "stats": {"llm_calls": 1, "cached_llm_calls": 0, "input_tokens": 0, "output_tokens": 0}}
    try:
        turn = provider.start(BASELINE_SYSTEM, final_spec).send_user(msg)
    except QuotaExhaustedError as e:
        return {**out, "status": "quota", "error": str(e)}
    except LLMError as e:
        return {**out, "status": "failed", "error": str(e)}

    out["model"] = turn.model or provider.model
    out["stats"].update(cached_llm_calls=int(turn.cached), input_tokens=turn.usage.input_tokens,
                        output_tokens=turn.usage.output_tokens)
    call = next((c for c in turn.tool_calls if c.name == "final_report"), None)
    if call:
        report = dict(call.args)
    else:  # answered in plain text: keep it, so it is still scored
        report = {"title": "", "summary": turn.text, "findings": []}
    report.setdefault("findings", [])
    report.setdefault("recommendations", [])
    report.setdefault("data_quality_notes", [])
    out["report"] = report

    # Grounding for the baseline = numbers traceable to what it was shown (profile + sample rows).
    from insightagent.evals.scoring import report_text

    shown = profile_numbers(prof) + [float(v) for r in rows for v in r
                                     if isinstance(v, (int, float)) and not isinstance(v, bool)]
    g = check_grounding(report_text(report), Ledger(), shown)
    out["grounding"] = {"checked": g.checked, "grounded": g.grounded, "rate": g.rate}
    out["stats"]["seconds"] = round(time.monotonic() - t0, 2)
    return out
