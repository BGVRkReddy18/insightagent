"""Run evaluation cases and aggregate the scores.

Free-tier friendly:
- every AI answer is cached on disk (.cache/llm), so a re-run replays finished calls for free;
- before each case, the harness checks that the live (uncached) calls left today can cover the case's
  worst case; otherwise it stops and says so;
- if the provider reports the daily quota is used up, it stops cleanly; re-run tomorrow to resume.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import yaml

from insightagent.agent.runner import run_agent
from insightagent.config import REPO_ROOT, Settings, get_settings
from insightagent.data.store import Dataset, DatasetError, get_dataset, ingest_file
from insightagent.evals.baseline import run_baseline
from insightagent.evals.scoring import score_case
from insightagent.llm.base import LLMProvider

EVAL_DIR = REPO_ROOT / "eval"
SYSTEMS = ("agent", "baseline")


def load_cases(path: Path | None = None) -> list[dict[str, Any]]:
    return yaml.safe_load((path or EVAL_DIR / "questions.yaml").read_text(encoding="utf-8"))["cases"]


def load_answers(dataset: str, seed: int, datasets_dir: Path | None = None) -> dict[str, Any]:
    p = (datasets_dir or EVAL_DIR / "datasets") / f"{dataset}_s{seed}.answers.json"
    return json.loads(p.read_text(encoding="utf-8"))


def eval_dataset(dataset: str, seed: int, datasets_dir: Path | None = None) -> Dataset:
    """Ingest eval/datasets/<dataset>_s<seed>.csv once, with a fixed id."""
    ds_id = f"eval-{dataset}-s{seed}"
    try:
        return get_dataset(ds_id)
    except DatasetError:
        d = datasets_dir or EVAL_DIR / "datasets"
        answers = load_answers(dataset, seed, d)
        return ingest_file(d / f"{dataset}_s{seed}.csv", answers["table"], source="eval", dataset_id=ds_id)


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9.]+", "-", text.lower()).strip("-")


def result_path(runs_dir: Path, system: str, model: str, case_id: str, seed: int) -> Path:
    return runs_dir / f"{system}__{slug(model)}" / f"{case_id}__s{seed}.json"


def run_one(system: str, provider: LLMProvider, case: dict[str, Any], seed: int, settings: Settings,
            datasets_dir: Path | None = None) -> dict[str, Any]:
    ds = eval_dataset(case["dataset"], seed, datasets_dir)
    answers = load_answers(case["dataset"], seed, datasets_dir)
    if system == "agent":
        rec = run_agent(provider, ds, case["question"], settings=settings,
                        run_id=f"eval-{case['id']}-s{seed}-{slug(provider.model)}")
        status = "quota" if rec.stop_reason == "quota" else rec.status
        out = {"status": status, "error": rec.error, "report": rec.report, "model": rec.model,
               "grounding": {k: rec.grounding.get(k) for k in ("checked", "grounded", "rate")},
               "stats": {k: getattr(rec.stats, k) for k in ("llm_calls", "cached_llm_calls", "input_tokens",
                                                            "output_tokens", "queries", "failed_queries",
                                                            "blocked_queries", "repaired_queries", "charts",
                                                            "checks", "checks_failed", "seconds")},
               "stop_reason": rec.stop_reason, "run_id": rec.id}
    elif system == "baseline":
        out = run_baseline(provider, ds, case["question"])
    else:
        raise ValueError(f"unknown system {system!r}")
    out.update(system=system, case_id=case["id"], seed=seed, dataset=case["dataset"], question=case["question"],
               score=score_case(case, answers, out.get("report")).to_dict(),
               finished_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    return out


def run_eval(system: str, provider: LLMProvider, *, seeds: list[int], case_ids: list[str] | None = None,
             max_live_calls: int = 18, force: bool = False, settings: Settings | None = None,
             runs_dir: Path | None = None, datasets_dir: Path | None = None,
             log: Callable[[str], None] = print) -> dict[str, Any]:
    s = settings or get_settings()
    runs_dir = runs_dir or EVAL_DIR / "runs"
    worst_case = s.max_llm_calls if system == "agent" else 1
    cases = [c for c in load_cases() if not case_ids or c["id"] in case_ids]
    live_used, done, skipped, stopped = 0, 0, 0, ""
    for seed in seeds:
        for case in cases:
            path = result_path(runs_dir, system, provider.model, case["id"], seed)
            if path.exists() and not force:
                skipped += 1
                continue
            if live_used + worst_case > max_live_calls:
                stopped = (f"stopped before {case['id']} (seed {seed}): it may need up to {worst_case} AI calls and "
                           f"only {max_live_calls - live_used} of today's {max_live_calls} are left")
                break
            log(f"> {system} | {provider.model} | {case['id']} | seed {seed}")
            out = run_one(system, provider, case, seed, s, datasets_dir)
            live_used += out["stats"]["llm_calls"] - out["stats"].get("cached_llm_calls", 0)
            if out["status"] == "quota":
                stopped = "the provider's daily quota is used up; run again after it resets to resume"
                break
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")
            done += 1
            sc = out["score"]
            log(f"  {out['status']}: found {sum(sc['targets'].values())}/{len(sc['targets'])} insights, "
                f"{sum(sc['facts'].values())}/{len(sc['facts'])} key facts, "
                f"false alarms {sum(sc['false_alarms'].values())}, {out['stats']['llm_calls']} AI calls")
        if stopped:
            break
    log(f"done {done}, already had {skipped}, live AI calls used {live_used}" + (f"; {stopped}" if stopped else ""))
    return {"done": done, "skipped": skipped, "live_calls": live_used, "stopped": stopped}


def rescore(runs_dir: Path | None = None, datasets_dir: Path | None = None) -> int:
    """Re-apply the current scoring rules to saved reports. No AI calls."""
    runs_dir = runs_dir or EVAL_DIR / "runs"
    cases = {c["id"]: c for c in load_cases()}
    n = 0
    for p in runs_dir.glob("*__*/*.json"):
        r = json.loads(p.read_text(encoding="utf-8"))
        case = cases.get(r["case_id"])
        if case is None:
            continue
        r["score"] = score_case(case, load_answers(r["dataset"], r["seed"], datasets_dir), r.get("report")).to_dict()
        p.write_text(json.dumps(r, indent=1, default=str), encoding="utf-8")
        n += 1
    return n


# ------------------------------------------------------------------ aggregation
def _ratio(n: float, d: float) -> float:
    return round(n / d, 4) if d else 0.0


def _notes() -> list[str]:
    p = EVAL_DIR / "notes.yaml"
    return (yaml.safe_load(p.read_text(encoding="utf-8")) or {}).get("notes", []) if p.exists() else []


def summarize(runs_dir: Path | None = None, guardrails: dict[str, Any] | None = None) -> dict[str, Any]:
    runs_dir = runs_dir or EVAL_DIR / "runs"
    planned = len(load_cases())
    systems, per_insight = [], {}
    for d in sorted(p for p in runs_dir.glob("*__*") if p.is_dir()):
        results = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(d.glob("*.json"))]
        if not results:
            continue
        system, _ = d.name.split("__", 1)
        model = results[0].get("model", "")
        name = f"{'Agent' if system == 'agent' else 'Baseline (no tools)'} · {model}"
        targets = [v for r in results for v in r["score"]["targets"].values()]
        facts = [v for r in results for v in r["score"]["facts"].values()]
        decoys = [v for r in results for v in r["score"]["false_alarms"].values()]
        checked = sum((r.get("grounding") or {}).get("checked") or 0 for r in results)
        grounded = sum((r.get("grounding") or {}).get("grounded") or 0 for r in results)
        st = [r["stats"] for r in results]
        systems.append({
            "name": name, "system": system, "model": model, "runs": len(results), "planned_runs": planned,
            "completed_reports": sum(1 for r in results if r["score"]["report_present"] and not r["score"]["partial"]),
            "insight_recall": _ratio(sum(targets), len(targets)),
            "fact_recall": _ratio(sum(facts), len(facts)),
            "grounding_rate": _ratio(grounded, checked), "numbers_checked": checked,
            "false_alarms": sum(decoys), "decoy_opportunities": len(decoys),
            "avg_llm_calls": round(sum(x["llm_calls"] for x in st) / len(st), 2),
            "avg_queries": round(sum(x.get("queries", 0) for x in st) / len(st), 2),
            "self_repaired_queries": sum(x.get("repaired_queries", 0) for x in st),
            "failed_queries": sum(x.get("failed_queries", 0) for x in st),
            "avg_tokens": round(sum(x.get("input_tokens", 0) + x.get("output_tokens", 0) for x in st) / len(st)),
            "avg_seconds": round(sum(x.get("seconds", 0) for x in st) / len(st), 1),
        })
        for r in results:
            for tid, found in r["score"]["targets"].items():
                per_insight.setdefault(tid, {}).setdefault(name, []).append(found)
    rows = []
    for tid, by_sys in per_insight.items():
        row: dict[str, Any] = {"insight": tid}
        for s in systems:
            v = by_sys.get(s["name"])
            row[s["name"]] = round(sum(v) / len(v), 2) if v else None
        rows.append(row)
    return {
        "available": bool(systems),
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "systems": systems,
        "per_insight": rows,
        "guardrails": guardrails,
        "notes": _notes(),
        "definitions": {
            "insight_recall": "share of planted problems the report found (keyword match within one finding)",
            "fact_recall": "share of answer-key numbers that appear in the report within tolerance",
            "grounding_rate": "share of numbers in the report found in a query result (baseline: in what it was shown)",
            "false_alarms": "normal patterns (decoys) reported as a problem",
        },
    }
