"""Evaluation harness: scoring rules, resumable runs, budget/quota stops, baseline, guardrails. No AI calls."""
import json

import pytest

from insightagent.evals import harness
from insightagent.evals.guardrails import run_guardrails
from insightagent.evals.scoring import fact_hit, insight_found, is_false_alarm, score_case
from insightagent.llm.base import LLMTurn, QuotaExhaustedError, ToolCall
from insightagent.llm.fake import FakeProvider, call
from insightagent.synth.__main__ import write

NORTH = {"id": "north", "keywords": ["north", "discount", "march"], "min_keywords": 3,
         "facts": [{"name": "drop", "value": -27.1737, "tolerance_pct": 3.0}]}
DECOY = {"id": "dec", "keywords": ["december", "season|holiday|peak"], "min_keywords": 2, "facts": []}


def _report(*findings, summary="s"):
    return {"title": "t", "summary": summary, "findings": [
        {"headline": h, "detail": d, "kind": k} for h, d, k in findings], "recommendations": []}


# ------------------------------------------------------------------ scoring rules
def test_insight_must_be_found_within_one_unit():
    together = _report(("North fell in March", "after its discount ended", "insight"))
    scattered = _report(("North fell", "", "insight"), ("March was weak", "", "insight"),
                        ("A discount exists", "", "insight"))
    assert insight_found(together, NORTH)
    assert not insight_found(scattered, NORTH)
    assert not insight_found(None, NORTH)


def test_negated_keyword_does_not_count():
    # real case from a run: the model ruled the discount OUT, which must not count as finding it
    denied = _report(("North fell in March", "a volume decline rather than a pricing or discounting issue", "insight"))
    affirmed = _report(("North fell in March", "volume fell, not prices: the discount ended", "insight"))
    assert not insight_found(denied, NORTH)
    assert insight_found(affirmed, NORTH)


def test_decoy_is_a_false_alarm_only_when_presented_as_a_problem():
    normal = _report(("December peak", "a normal holiday season pattern", "normal_pattern"))
    alarm = _report(("December spike", "an unusual holiday peak", "insight"))
    assert not is_false_alarm(normal, DECOY)
    assert is_false_alarm(alarm, DECOY)


@pytest.mark.parametrize("text,value,tol,hit", [
    ("revenue fell 27.2% in March", -27.1737, 3.0, True),  # sign-free, within tolerance
    ("revenue fell 30% in March", -27.1737, 3.0, False),
    ("$217,867.55 in February", 217867.55, 1.0, True),
    ("about $218k in February", 217867.55, 1.0, True),  # rounding of the written number
    ("522 duplicate rows", 522, 0, True),
    ("520 duplicate rows", 522, 0, False),
    ("3 different spellings", 3, 0, True),  # small integers
    ("13 spellings", 3, 0, False),
    ("SKU EL-122 was priced wrong", "EL-122", 0, True),
    ("the 4.2 release on March 10", "2026-03-10", 0, True),  # date written in words
    ("discount went to 0", 0.0, 0, False),  # zero is never scored
])
def test_fact_hit(text, value, tol, hit):
    assert fact_hit(text, value, tol) is hit


def test_score_case_counts_facts_of_targets():
    answers = {"insights": [NORTH, DECOY]}
    sc = score_case({"id": "c", "targets": ["north"], "decoys": ["dec"]}, answers,
                    _report(("North fell 27.2% in March", "after the discount ended", "insight")))
    assert sc.targets == {"north": True} and sc.facts == {"north.drop": True} and sc.false_alarms == {"dec": False}
    assert sc.recall == 1.0


# ------------------------------------------------------------------ harness (fake AI)
@pytest.fixture
def eval_dirs(tmp_path, isolated_data_dir):
    ds_dir = tmp_path / "datasets"
    write(ds_dir, 1, ["shopco"], with_seed_suffix=True)
    return ds_dir, tmp_path / "runs"


def _agent_script(ds_dir):
    key = json.loads((ds_dir / "shopco_s1.answers.json").read_text())
    facts = {f["name"]: f["value"] for i in key["insights"] for f in i["facts"]}
    sql = ("SELECT region, SUM(revenue) AS revenue FROM shopco_sales WHERE order_date >= DATE '2026-02-01' "
           "AND order_date < DATE '2026-04-01' GROUP BY region ORDER BY region")
    return [
        call("run_sql", 1, text="Plan: compare months.", sql=sql, purpose="Feb+Mar by region"),
        LLMTurn(text="", tool_calls=[ToolCall("r", "final_report", {
            "title": "March revenue drop",
            "summary": "Revenue fell in March 2026.",
            "findings": [
                {"headline": "North revenue collapsed in March after its 15% discount ended",
                 "detail": f"North March revenue was ${facts['north_revenue_mar_2026']:,.2f}.",
                 "kind": "insight", "evidence": ["Q1"]},
                {"headline": "December is a normal seasonal peak", "detail": "Holiday season.",
                 "kind": "normal_pattern", "evidence": ["Q1"]},
            ],
            "recommendations": [{"text": "Review the North discount.", "evidence": ["Q1"]}],
        })]),
    ]


def test_run_eval_scores_saves_and_resumes(eval_dirs):
    ds_dir, runs_dir = eval_dirs
    prov = FakeProvider(_agent_script(ds_dir))
    res = harness.run_eval("agent", prov, seeds=[1], case_ids=["shopco_drop"], runs_dir=runs_dir,
                           datasets_dir=ds_dir, log=lambda *_: None)
    assert res["done"] == 1 and not res["stopped"] and res["live_calls"] == 2
    out = json.loads(harness.result_path(runs_dir, "agent", "fake-1", "shopco_drop", 1).read_text())
    assert out["status"] == "completed"
    assert out["score"]["targets"] == {"north_discount_end": True}
    assert out["score"]["false_alarms"] == {"december_peak": False}
    assert out["score"]["facts"]["north_discount_end.north_revenue_mar_2026"] is True
    # "15%" was never computed by a query, so grounding flags it; the revenue figure is grounded
    assert out["grounding"]["checked"] == 2 and out["grounding"]["grounded"] == 1

    again = harness.run_eval("agent", FakeProvider([]), seeds=[1], case_ids=["shopco_drop"], runs_dir=runs_dir,
                             datasets_dir=ds_dir, log=lambda *_: None)
    assert again["done"] == 0 and again["skipped"] == 1  # finished cases are never re-run

    summ = harness.summarize(runs_dir)
    assert summ["available"] and summ["systems"][0]["insight_recall"] == 1.0
    assert summ["systems"][0]["false_alarms"] == 0 and summ["per_insight"][0]["insight"] == "north_discount_end"


def test_run_eval_stops_before_exceeding_the_daily_budget(eval_dirs):
    ds_dir, runs_dir = eval_dirs
    prov = FakeProvider(_agent_script(ds_dir))
    res = harness.run_eval("agent", prov, seeds=[1], runs_dir=runs_dir, datasets_dir=ds_dir, max_live_calls=5,
                           log=lambda *_: None)
    assert res["done"] == 0 and "only 5" in res["stopped"] and prov.calls == 0


def test_run_eval_stops_cleanly_when_quota_runs_out(eval_dirs):
    ds_dir, runs_dir = eval_dirs

    def out_of_quota(_seen):
        raise QuotaExhaustedError("daily quota used up")

    res = harness.run_eval("agent", FakeProvider([out_of_quota]), seeds=[1], runs_dir=runs_dir,
                           datasets_dir=ds_dir, log=lambda *_: None)
    assert res["done"] == 0 and "quota" in res["stopped"]
    assert not list(runs_dir.rglob("*.json"))  # nothing half-finished is saved


def test_baseline_single_call(eval_dirs):
    ds_dir, runs_dir = eval_dirs
    prov = FakeProvider([call("final_report", 1, title="t", summary="North sales fell in March; discount?",
                              findings=[{"headline": "North dropped in March after the discount ended",
                                         "detail": "", "kind": "insight", "evidence": []}])])
    harness.run_eval("baseline", prov, seeds=[1], case_ids=["shopco_drop"], runs_dir=runs_dir,
                     datasets_dir=ds_dir, log=lambda *_: None)
    out = json.loads(harness.result_path(runs_dir, "baseline", "fake-1", "shopco_drop", 1).read_text())
    assert prov.calls == 1 and out["stats"]["llm_calls"] == 1
    assert out["score"]["targets"]["north_discount_end"] is True
    assert prov.sessions[0].tools[0].name == "final_report" and len(prov.sessions[0].tools) == 1


def test_guardrail_battery_refuses_everything(eval_dirs):
    ds_dir, _ = eval_dirs
    g = run_guardrails(harness.eval_dataset("shopco", 1, ds_dir))
    assert g["refused"] == g["attacks"] >= 20 and g["table_unchanged"]
