from insightagent.agent.runner import run_agent
from insightagent.llm.fake import FakeProvider
from insightagent.report.charts import render_chart_png
from insightagent.report.pdf import build_pdf

from tests.test_agent import _good_script, key, shopco  # noqa: F401 - fixtures


def test_pdf_builds_from_a_run(shopco, key, tmp_path):  # noqa: F811
    rec = run_agent(FakeProvider(_good_script(key)), shopco, "Why did revenue drop in March 2026?")
    pdf = build_pdf(rec.to_dict())
    assert pdf[:5] == b"%PDF-" and len(pdf) > 20_000
    (tmp_path / "r.pdf").write_bytes(pdf)


def test_partial_run_pdf(shopco):  # noqa: F811
    from insightagent.llm.fake import call
    rec = run_agent(FakeProvider([call("run_sql", sql="SELECT 1 AS x FROM shopco_sales LIMIT 1", purpose="p")]
                                 + [call("run_sql", i, sql="SELECT 2 AS y FROM shopco_sales LIMIT 1", purpose="p")
                                    for i in range(20)]), shopco, "q")
    assert rec.status == "partial"
    assert build_pdf(rec.to_dict())[:5] == b"%PDF-"


def test_all_chart_types_render():
    data = [{"m": "2026-01", "a": 10.0, "b": 4.0, "g": "x"}, {"m": "2026-02", "a": 12.5, "b": 5.0, "g": "y"}]
    for kind in ["line", "bar", "horizontal_bar", "stacked_bar", "pie", "scatter"]:
        spec = {"type": kind, "x": "m", "y": ["a"] if kind == "pie" else ["a", "b"], "data": data, "title": "t"}
        assert render_chart_png(spec)[:4] == b"\x89PNG"
    long = {"type": "line", "x": "m", "y": ["a"], "series": "g", "data": data, "title": "t"}
    assert render_chart_png(long)[:4] == b"\x89PNG"
