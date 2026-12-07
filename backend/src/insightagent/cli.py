"""Command line:

    insightagent check                       # is the AI key set up? which models are available?
    insightagent ask samples/shopco.csv "Why did revenue drop in March 2026?"
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from insightagent.config import get_settings

C = {"dim": "\033[2m", "b": "\033[1m", "g": "\033[32m", "r": "\033[31m", "y": "\033[33m", "c": "\033[36m", "0": "\033[0m"}


def _print_event(ev: dict) -> None:
    t, k = f"{C['dim']}{ev['t']:6.1f}s{C['0']}", ev["type"]
    if k == "run_started":
        print(f"{t} {C['b']}Run started{C['0']} · {ev['provider']}/{ev['model']} · budget {ev['budget']}")
    elif k == "profile":
        print(f"{t} Profiled: {ev['row_count']:,} rows × {ev['column_count']} columns")
    elif k == "llm_call":
        cached = " (cached)" if ev["cached"] else ""
        print(f"{t} {C['dim']}AI call {ev['n']}/{ev['max']} · in {ev['input_tokens']} / out {ev['output_tokens']} tokens{cached}{C['0']}")
    elif k in ("plan", "thought"):
        label = "PLAN" if k == "plan" else "Thinking"
        print(f"{t} {C['c']}{label}:{C['0']} " + ev["text"].replace("\n", "\n         "))
    elif k == "query":
        print(f"{t} {C['b']}{ev['id']}{C['0']} {ev['purpose']}\n         {C['dim']}{ev['sql'][:300]}{C['0']}")
    elif k == "query_result":
        rep = f" {C['g']}(auto-repaired {ev['repair_of']}){C['0']}" if ev.get("repair_of") else ""
        print(f"{t}   {C['g']}✓{C['0']} {ev['row_count']} rows in {ev['elapsed_ms']} ms{rep}")
    elif k == "query_error":
        print(f"{t}   {C['r']}✗ {ev['kind']}:{C['0']} {ev['error'][:200]}")
    elif k == "chart":
        print(f"{t} 📊 {ev['id']} {ev['type']}: {ev['title']}")
    elif k == "check":
        mark = f"{C['g']}PASS" if ev["passed"] else f"{C['r']}FAIL"
        print(f"{t} ✔ {ev['id']} {mark}{C['0']} {ev['description']}")
    elif k == "model_fallback":
        print(f"{t} {C['y']}⚠ {ev['reason']} ({ev['from']} → {ev['to']}){C['0']}")
    elif k in ("budget_warning", "budget_stop"):
        print(f"{t} {C['y']}⚠ {ev.get('message') or ev.get('reason')}{C['0']}")
    elif k == "error":
        print(f"{t} {C['r']}ERROR: {ev['message']}{C['0']}")


def _print_report(rec) -> None:
    r = rec.report
    print("\n" + "═" * 78)
    if not r:
        print(f"{C['r']}No report ({rec.status}): {rec.error}{C['0']}")
        return
    print(f"{C['b']}{r['title']}{C['0']}\n\n{r['summary']}\n")
    for i, f in enumerate(r["findings"], 1):
        ev = ", ".join(f["evidence"]) or "none"
        flag = f"  {C['y']}⚠ unverified numbers: {f['ungrounded_numbers']}{C['0']}" if f["ungrounded_numbers"] else ""
        print(f"{i}. [{f['kind']}] {C['b']}{f['headline']}{C['0']}\n   {f['detail']}\n   {C['dim']}evidence: {ev}{C['0']}{flag}")
    if r["recommendations"]:
        print(f"\n{C['b']}Recommendations{C['0']}")
        for x in r["recommendations"]:
            print(f" • {x['text']}")
    for title, items in (("Data quality", r["data_quality_notes"]), ("Limitations", r["limitations"])):
        if items:
            print(f"\n{C['b']}{title}{C['0']}")
            for x in items:
                print(f" • {x}")
    g, st = rec.grounding, rec.stats
    print("\n" + "─" * 78)
    print(f"Grounding: {g.get('grounded', 0)}/{g.get('checked', 0)} numbers traced to queries ({g.get('rate', 1):.0%})")
    print(f"AI calls {st.llm_calls} ({st.cached_llm_calls} cached) · tokens {st.input_tokens:,} in / {st.output_tokens:,} out"
          f" · queries {st.queries} (failed {st.failed_queries}, repaired {st.repaired_queries}, blocked {st.blocked_queries})"
          f" · {st.seconds}s · status {rec.status}")


def cmd_check(_: argparse.Namespace) -> int:
    s = get_settings()
    print(f"LLM_PROVIDER = {s.llm_provider}   LLM_MODEL = {s.llm_model or '(default)'}")
    if s.llm_provider == "gemini":
        if not s.gemini_api_key:
            print("GEMINI_API_KEY is NOT set. See the setup steps in the README.")
            return 1
        print(f"GEMINI_API_KEY is set (ends with ...{s.gemini_api_key[-4:]}).")
        from google import genai

        try:
            client = genai.Client(api_key=s.gemini_api_key)
            names = sorted(m.name.removeprefix("models/") for m in client.models.list()
                           if "generateContent" in (m.supported_actions or []))
        except Exception as e:  # noqa: BLE001
            print(f"Could not list models: {e}")
            return 1
        flash = [n for n in names if "flash" in n]
        print(f"Available Flash models ({len(flash)}):\n  " + "\n  ".join(flash))
    else:
        print("ANTHROPIC_API_KEY is " + ("set." if s.anthropic_api_key else "not set (an `ant auth login` profile also works)."))
    return 0


def cmd_ask(a: argparse.Namespace) -> int:
    from insightagent.agent.runner import run_agent
    from insightagent.data.store import ingest_file
    from insightagent.llm import LLMError, get_provider

    path = Path(a.file)
    if not path.exists():
        print(f"File not found: {path}")
        return 1
    try:
        provider = get_provider()
    except LLMError as e:
        print(f"{C['r']}{e}{C['0']}")
        return 1
    ds = ingest_file(path, a.name or path.name, source="cli")
    rec = run_agent(provider, ds, a.question, on_event=_print_event)
    _print_report(rec)
    if a.json:
        Path(a.json).write_text(json.dumps(rec.to_dict(), indent=2, default=str), encoding="utf-8")
        print(f"Saved run to {a.json}")
    return 0 if rec.status == "completed" else 2


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="insightagent")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check", help="Check AI provider setup").set_defaults(fn=cmd_check)
    p = sub.add_parser("ask", help="Ask a question about a CSV/Excel file")
    p.add_argument("file")
    p.add_argument("question")
    p.add_argument("--name", help="Display name (sets the SQL table name)")
    p.add_argument("--json", help="Save the full run record to this file")
    p.set_defaults(fn=cmd_ask)
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
