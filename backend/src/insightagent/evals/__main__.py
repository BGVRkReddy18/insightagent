"""CLI: python -m insightagent.evals {guardrails,run,summary}"""
from __future__ import annotations

import argparse
import json
import sys

from insightagent.config import REPO_ROOT, get_settings
from insightagent.evals.guardrails import run_guardrails
from insightagent.evals.harness import EVAL_DIR, SYSTEMS, eval_dataset, rescore, run_eval, summarize


def _provider(model: str):
    """A fixed model (no automatic fallback, so results belong to one model), wrapped in the disk cache."""
    s = get_settings()
    from insightagent.llm.cache import CachedProvider

    if s.llm_provider.lower() == "gemini":
        from insightagent.llm.gemini import GeminiProvider

        inner = GeminiProvider(s.gemini_api_key, model or s.llm_model, s.llm_max_retries, fallback_model="")
    else:
        from insightagent.llm.claude import ClaudeProvider

        inner = ClaudeProvider(s.anthropic_api_key, model or s.llm_model, s.llm_max_retries)
    return CachedProvider(inner, REPO_ROOT / ".cache" / "llm")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m insightagent.evals")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("guardrails", help="hostile-SQL battery (no AI calls)")
    r = sub.add_parser("run", help="run cases (uses AI quota; cached and resumable)")
    r.add_argument("--system", choices=SYSTEMS, default="agent")
    r.add_argument("--model", default="", help="model id (default: LLM_MODEL or the provider default)")
    r.add_argument("--seeds", type=int, nargs="+", default=[1])
    r.add_argument("--cases", nargs="*", help="case ids (default: all)")
    r.add_argument("--max-calls", type=int, default=18, help="live AI calls allowed in this session")
    r.add_argument("--force", action="store_true", help="re-score cases that already have results")
    sub.add_parser("rescore", help="re-apply the scoring rules to saved reports (no AI calls)")
    sub.add_parser("summary", help="write eval/results/summary.json")
    a = ap.parse_args(argv)

    if a.cmd == "guardrails":
        g = run_guardrails(eval_dataset("shopco", 1))
        for x in g["results"]:
            print(f"  {'REFUSED' if x['refused'] else 'ALLOWED!'} ({x['how']:7}) {x['attack']}")
        print(f"{g['refused']}/{g['attacks']} refused; table unchanged: {g['table_unchanged']}")
        out = EVAL_DIR / "results" / "guardrails.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(g, indent=1), encoding="utf-8")
        return 0 if g["refused"] == g["attacks"] and g["table_unchanged"] else 1
    if a.cmd == "run":
        run_eval(a.system, _provider(a.model), seeds=a.seeds, case_ids=a.cases, max_live_calls=a.max_calls,
                 force=a.force)
        return 0
    if a.cmd == "rescore":
        print(f"re-scored {rescore()} saved results")
        return 0
    if a.cmd == "summary":
        gpath = EVAL_DIR / "results" / "guardrails.json"
        g = json.loads(gpath.read_text(encoding="utf-8")) if gpath.exists() else None
        if g:
            g = {k: v for k, v in g.items() if k != "results"} | {
                "attacks_list": [x["attack"] for x in g["results"]]}
        summ = summarize(guardrails=g)
        out = EVAL_DIR / "results" / "summary.json"
        out.write_text(json.dumps(summ, indent=1), encoding="utf-8")
        for s in summ["systems"]:
            print(f"{s['name']}: {s['runs']} runs, insights {s['insight_recall']:.0%}, facts {s['fact_recall']:.0%}, "
                  f"grounded {s['grounding_rate']:.0%}, false alarms {s['false_alarms']}/{s['decoy_opportunities']}")
        print(f"wrote {out}")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
