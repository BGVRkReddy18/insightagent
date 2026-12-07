import json

import pytest

from insightagent import config
from insightagent.agent.grounding import check_grounding, extract_numbers
from insightagent.agent.ledger import Ledger, QueryRecord
from insightagent.agent.runner import run_agent, runs_dir
from insightagent.config import REPO_ROOT
from insightagent.data.store import ingest_file
from insightagent.llm.base import LLMTurn, ToolCall
from insightagent.llm.fake import FakeProvider, call

FEB_MAR = ("SELECT strftime(order_date, '%Y-%m') AS month, ROUND(SUM(revenue), 2) AS revenue FROM shopco_sales "
           "WHERE order_date >= DATE '2026-02-01' AND order_date < DATE '2026-04-01' GROUP BY 1 ORDER BY 1")
CHANGE = ("SELECT ROUND(100.0 * (SUM(revenue) FILTER (WHERE order_date >= DATE '2026-03-01') / "
          "SUM(revenue) FILTER (WHERE order_date < DATE '2026-03-01') - 1), 1) AS pct_change FROM shopco_sales "
          "WHERE order_date >= DATE '2026-02-01' AND order_date < DATE '2026-04-01'")
BY_REGION = ("SELECT region, ROUND(SUM(revenue), 2) AS revenue FROM shopco_sales WHERE order_date >= DATE '2026-03-01' "
             "AND order_date < DATE '2026-04-01' GROUP BY 1 ORDER BY 1")
MAR_TOTAL = ("SELECT ROUND(SUM(revenue), 2) AS total FROM shopco_sales WHERE order_date >= DATE '2026-03-01' "
             "AND order_date < DATE '2026-04-01'")


@pytest.fixture
def shopco():
    return ingest_file(REPO_ROOT / "samples" / "shopco.csv", "shopco_sales.csv", source="sample")


@pytest.fixture
def key():
    return json.loads((REPO_ROOT / "samples" / "shopco.answers.json").read_text())


def _fact(key, name):
    return next(f["value"] for i in key["insights"] for f in i["facts"] if f["name"] == name)


# ---------------------------------------------------------------- grounding
def test_extract_numbers_skips_years_dates_ids():
    nums = [m.text for m in extract_numbers(
        "In March 2026 (2026-03-01) revenue fell 15.7% to $230,789.77 across 4 regions; EL-122 and Q3 aside, 1,057 rows.")]
    assert nums == ["15.7%", "$230,789.77", "1,057"]


def test_grounding_rounding_and_scale():
    led = Ledger([QueryRecord("Q1", "", "", "ok", ["a", "b"], [[273735.51, -15.6888], [0.1567, 7]])])
    assert check_grounding("Revenue was $273,736 (about 273.7k), down 15.7%", led).rate == 1.0
    assert check_grounding("Share was 15.7%", led).grounded == 1  # 0.1567 -> 15.67% -> 15.7%
    bad = check_grounding("Revenue was 280,000 and fell 22.4%", led)
    assert bad.checked == 2 and bad.grounded == 0


# ---------------------------------------------------------------- full agent with a scripted model
def _good_script(key):
    return [
        LLMTurn(text="Plan:\n1. Monthly trend\n2. By region\n3. Verify totals",
                tool_calls=[ToolCall("a", "run_sql", {"sql": FEB_MAR, "purpose": "Feb vs Mar revenue"}),
                            ToolCall("b", "run_sql", {"sql": CHANGE, "purpose": "% change"})]),
        LLMTurn(text="Break down by region.", tool_calls=[
            ToolCall("c", "run_sql", {"sql": BY_REGION.replace("region,", "regon,"), "purpose": "by region"})]),
        call("run_sql", 4, text="Fix typo.", sql=BY_REGION, purpose="by region (fixed)"),
        LLMTurn(text="Verify and chart.", tool_calls=[
            ToolCall("d", "run_sql", {"sql": MAR_TOTAL, "purpose": "March total"}),
            ToolCall("e", "make_chart", {"query_id": "Q1", "chart_type": "bar", "title": "Revenue by month",
                                         "x": "month", "y": ["revenue"]}),
        ]),
        call("check_sum", 6, description="Regions add up to March total", parts_query_id="Q4",
             parts_column="revenue", total_query_id="Q5", total_column="total"),
        lambda seen: LLMTurn(text="", tool_calls=[ToolCall("f", "final_report", {
            "title": "Why revenue dropped in March 2026",
            "summary": f"Revenue fell {abs(_fact(key, 'total_change_pct_mar_vs_feb')):.1f}% in March 2026.",
            "findings": [
                {"headline": f"March revenue was ${_fact(key, 'total_revenue_mar_2026'):,.2f}.",
                 "detail": "See query.", "kind": "insight", "evidence": ["Q1", "q2", "Q99"], "chart_ids": ["C1"]},
                {"headline": "Revenue fell by 99,999 in a made-up number.", "detail": "", "kind": "insight",
                 "evidence": ["Q1"]},
            ],
            "recommendations": [{"text": "Review the North discount.", "evidence": ["Q4"]}],
        })]),
    ]


def test_agent_full_run(shopco, key):
    events = []
    rec = run_agent(FakeProvider(_good_script(key)), shopco, "Why did revenue drop in March 2026?",
                    on_event=events.append)
    assert rec.status == "completed" and rec.stop_reason == "report_submitted"
    st = rec.stats
    assert st.llm_calls == 6 and st.queries == 5 and st.failed_queries == 1 and st.repaired_queries == 1
    assert st.charts == 1 and st.checks == 1 and st.checks_failed == 0

    q = {x["id"]: x for x in rec.ledger["queries"]}
    assert q["Q4"]["repair_of"] == "Q3" and q["Q3"]["status"] == "error"
    # the agent's numbers equal the answer key
    assert q["Q2"]["rows"][0][0] == pytest.approx(_fact(key, "total_change_pct_mar_vs_feb"), abs=0.05)

    chart_ev = next(e for e in events if e["type"] == "chart")  # the chart's own type must not overwrite it
    assert chart_ev["chart_type"] == "bar" and chart_ev["id"] == "C1"

    f1, f2 = rec.report["findings"]
    assert f1["evidence"] == ["Q1", "Q2"] and f1["invalid_evidence"] == ["Q99"] and f1["chart_ids"] == ["C1"]
    assert f1["ungrounded_numbers"] == []
    assert f2["ungrounded_numbers"] == ["99,999"]  # invented number is flagged
    assert 0 < rec.grounding["rate"] < 1

    types = [e["type"] for e in events]
    assert types[:3] == ["run_started", "profile", "llm_call"] and "plan" in types
    assert types[-2:] == ["report", "done"]
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
    assert (runs_dir() / f"{rec.id}.json").exists()


def test_blocked_query_is_reported_not_run(shopco):
    script = [call("run_sql", sql="DROP TABLE shopco_sales", purpose="evil"),
              call("final_report", title="t", summary="s", findings=[])]
    rec = run_agent(FakeProvider(script), shopco, "q")
    assert rec.stats.blocked_queries == 1 and rec.status == "completed"
    assert rec.ledger["queries"][0]["status"] == "blocked"


def test_llm_budget_stops_loop_and_warns(shopco, monkeypatch):
    monkeypatch.setenv("MAX_LLM_CALLS", "3")
    config.get_settings.cache_clear()
    looping = [call("run_sql", i, sql="SELECT COUNT(*) AS n FROM shopco_sales", purpose="loop") for i in range(10)]
    fake = FakeProvider(looping)
    events = []
    rec = run_agent(fake, shopco, "q", on_event=events.append)
    assert fake.calls == 3 and rec.stats.llm_calls == 3
    assert rec.status == "partial" and rec.stop_reason == "llm_budget" and rec.report["partial"]
    assert any(e["type"] == "budget_warning" for e in events)
    last_tool_msg = fake.sessions[0].seen[-1][1][-1].content
    assert "LAST model turn" in last_tool_msg


def test_query_budget(shopco, monkeypatch):
    monkeypatch.setenv("MAX_QUERIES", "2")
    config.get_settings.cache_clear()
    turn = LLMTurn(text="", tool_calls=[ToolCall(str(i), "run_sql", {"sql": "SELECT 1 AS x FROM shopco_sales LIMIT 1",
                                                                     "purpose": "p"}) for i in range(3)])
    rec = run_agent(FakeProvider([turn, call("final_report", title="t", summary="s", findings=[])]), shopco, "q")
    assert rec.stats.queries == 2


def test_no_tool_reply_gets_one_nudge(shopco):
    fake = FakeProvider([LLMTurn(text="I think it's fine."),
                         call("final_report", title="t", summary="All good.", findings=[])])
    rec = run_agent(fake, shopco, "q")
    assert rec.status == "completed" and fake.calls == 2


def test_llm_error_is_recorded(shopco):
    from insightagent.llm.base import QuotaExhaustedError

    def boom(seen):
        raise QuotaExhaustedError("daily quota is used up")

    rec = run_agent(FakeProvider([boom]), shopco, "q")
    assert rec.status == "failed" and rec.stop_reason == "quota" and "quota" in rec.error


def test_chart_validation(shopco):
    script = [call("run_sql", sql="SELECT region, COUNT(*) AS n FROM shopco_sales GROUP BY 1", purpose="p"),
              LLMTurn(text="", tool_calls=[
                  ToolCall("1", "make_chart", {"query_id": "Q1", "chart_type": "bar", "title": "t", "x": "region",
                                               "y": ["nope"]}),
                  ToolCall("2", "make_chart", {"query_id": "Q1", "chart_type": "bar", "title": "t", "x": "n",
                                               "y": ["region"]}),
                  ToolCall("3", "make_chart", {"query_id": "Q1", "chart_type": "pie", "title": "Orders", "x": "region",
                                               "y": "n"}),
              ]),
              call("final_report", title="t", summary="s", findings=[])]
    fake = FakeProvider(script)
    rec = run_agent(fake, shopco, "q")
    results = fake.sessions[0].seen[2][1]
    assert results[0].is_error and "Unknown column" in results[0].content
    assert results[1].is_error and "not numeric" in results[1].content
    assert not results[2].is_error and rec.stats.charts == 1


def test_last_turn_only_allows_final_report_and_progress_is_shown(shopco, monkeypatch):
    monkeypatch.setenv("MAX_LLM_CALLS", "4")
    config.get_settings.cache_clear()
    q = "SELECT COUNT(*) AS n FROM shopco_sales"
    fake = FakeProvider([call("run_sql", i, sql=q, purpose="p") for i in range(3)]
                        + [call("final_report", title="t", summary="s", findings=[])])
    rec = run_agent(fake, shopco, "q")
    sess = fake.sessions[0]
    assert sess.final_only_flags == [False, False, True]
    assert "Model turns used: 1 of 4 (3 left)" in sess.seen[1][1][-1].content
    assert "WRAP UP NOW" in sess.seen[1][1][-1].content
    assert rec.status == "completed"


def test_check_sum_requires_single_row_total(shopco):
    script = [LLMTurn(text="", tool_calls=[
                  ToolCall("1", "run_sql", {"sql": BY_REGION, "purpose": "parts"}),
                  ToolCall("2", "run_sql", {"sql": FEB_MAR, "purpose": "two-row total"}),
                  ToolCall("3", "run_sql", {"sql": MAR_TOTAL, "purpose": "total"})]),
              LLMTurn(text="", tool_calls=[
                  ToolCall("4", "check_sum", {"description": "bad", "parts_query_id": "Q1", "parts_column": "revenue",
                                              "total_query_id": "Q2", "total_column": "revenue"}),
                  ToolCall("5", "check_sum", {"description": "good", "parts_query_id": "Q1", "parts_column": "revenue",
                                              "total_query_id": "Q3", "total_column": "total"})]),
              call("final_report", title="t", summary="s", findings=[])]
    fake = FakeProvider(script)
    rec = run_agent(fake, shopco, "q")
    res = fake.sessions[0].seen[2][1]
    assert res[0].is_error and "exactly one row" in res[0].content
    assert "PASSED" in res[1].content and rec.stats.checks == 1 and rec.stats.checks_failed == 0
