"""Build a polished PDF report from a RunRecord dict (pure Python: ReportLab + matplotlib)."""
from __future__ import annotations

import io
from datetime import datetime
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

from insightagent.data.query import format_cell
from insightagent.report.charts import render_chart_png

INDIGO = colors.HexColor("#4F46E5")
INK = colors.HexColor("#0F172A")
MUTED = colors.HexColor("#64748B")
LINE = colors.HexColor("#E2E8F0")
SOFT = colors.HexColor("#F8FAFC")
GREEN = colors.HexColor("#059669")
AMBER = colors.HexColor("#B45309")
KIND_STYLE = {"insight": ("Insight", INDIGO), "data_quality": ("Data quality", AMBER),
              "normal_pattern": ("Normal pattern", MUTED)}

S = {
    "title": ParagraphStyle("title", fontName="Helvetica-Bold", fontSize=19, leading=23, textColor=INK),
    "meta": ParagraphStyle("meta", fontName="Helvetica", fontSize=8.5, leading=12, textColor=MUTED),
    "h2": ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=12, leading=16, textColor=INK, spaceBefore=10,
                         spaceAfter=6),
    "body": ParagraphStyle("body", fontName="Helvetica", fontSize=9.5, leading=14, textColor=INK),
    "summary": ParagraphStyle("summary", fontName="Helvetica", fontSize=10.5, leading=15.5, textColor=INK),
    "headline": ParagraphStyle("headline", fontName="Helvetica-Bold", fontSize=10.5, leading=14, textColor=INK),
    "small": ParagraphStyle("small", fontName="Helvetica", fontSize=7.5, leading=10, textColor=MUTED),
    "code": ParagraphStyle("code", fontName="Courier", fontSize=7, leading=9, textColor=INK),
    "cell": ParagraphStyle("cell", fontName="Helvetica", fontSize=7, leading=9, textColor=INK, alignment=TA_LEFT),
}


def _cell(v: Any) -> str:
    """Readable table cell: thousands separators for numbers (ids/years stay as-is)."""
    if isinstance(v, bool) or v is None:
        return format_cell(v)
    if isinstance(v, int) and abs(v) >= 10000:
        return f"{v:,}"
    if isinstance(v, float) and abs(v) >= 1000:
        return f"{v:,.2f}".rstrip("0").rstrip(".") if not v.is_integer() else f"{int(v):,}"
    return format_cell(v)


def _p(text: str, style: str = "body") -> Paragraph:
    return Paragraph(escape(text or "").replace("\n", "<br/>"), S[style])


def _chip(text: str, color: colors.Color) -> str:
    return f'<font color="{color.hexval().replace("0x", "#")}"><b>{escape(text)}</b></font>'


def _footer(canvas, doc) -> None:  # noqa: ANN001 - reportlab callback
    canvas.saveState()
    canvas.setFillColor(INDIGO)
    canvas.rect(0, A4[1] - 6, A4[0], 6, stroke=0, fill=1)
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(MUTED)
    canvas.drawString(18 * mm, 10 * mm, "InsightAgent · every number links to the query that produced it")
    canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
    canvas.restoreState()


def build_pdf(run: dict[str, Any]) -> bytes:
    report = run.get("report") or {}
    ledger = run.get("ledger") or {}
    charts = {c["id"]: c for c in ledger.get("charts", [])}
    queries = {q["id"]: q for q in ledger.get("queries", [])}
    g = run.get("grounding") or {}
    st = run.get("stats") or {}

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=18 * mm,
                            bottomMargin=18 * mm, title=report.get("title", "InsightAgent report"),
                            author="InsightAgent")
    width = A4[0] - 36 * mm
    story: list[Any] = []

    # ---- header
    created = run.get("created_at", "")
    try:
        created = datetime.fromisoformat(created).strftime("%d %b %Y, %H:%M UTC")
    except ValueError:
        pass
    story += [Paragraph("INSIGHTAGENT REPORT", ParagraphStyle("k", parent=S["small"], textColor=INDIGO,
                                                              fontName="Helvetica-Bold")),
              Spacer(1, 3), _p(report.get("title", "Analysis report"), "title"), Spacer(1, 4),
              _p(f"Question: {run.get('question', '')}", "meta"),
              _p(f"Dataset: {run.get('dataset_name', '')}  ·  Model: {run.get('provider', '')}/{run.get('model', '')}"
                 f"  ·  {created}", "meta"), Spacer(1, 8)]

    # ---- trust strip
    checked, grounded = g.get("checked", 0), g.get("grounded", 0)
    tiles = [
        ("Numbers verified", f"{grounded}/{checked}" if checked else "n/a"),
        ("Queries run", str(st.get("queries", 0))),
        ("Checks passed", f"{st.get('checks', 0) - st.get('checks_failed', 0)}/{st.get('checks', 0)}"),
        ("Self-repaired queries", str(st.get("repaired_queries", 0))),
    ]
    t = Table([[Paragraph(f'<font size="14"><b>{escape(v)}</b></font><br/><font size="7" color="#64748B">'
                          f"{escape(k)}</font>", S["body"]) for k, v in tiles]], colWidths=[width / 4] * 4)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), SOFT), ("BOX", (0, 0), (-1, -1), 0.6, LINE),
                           ("INNERGRID", (0, 0), (-1, -1), 0.6, LINE), ("TOPPADDING", (0, 0), (-1, -1), 7),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 7), ("LEFTPADDING", (0, 0), (-1, -1), 9)]))
    story += [t, Spacer(1, 10)]

    if report.get("partial"):
        story.append(_p("Warning: this run is incomplete. It is shown for transparency; do not treat it as an answer.",
                        "headline"))

    # ---- summary
    story += [_p("Executive summary", "h2")]
    box = Table([[_p(report.get("summary", ""), "summary")]], colWidths=[width])
    box.setStyle(TableStyle([("LINEBEFORE", (0, 0), (0, -1), 3, INDIGO), ("LEFTPADDING", (0, 0), (-1, -1), 10),
                             ("BACKGROUND", (0, 0), (-1, -1), SOFT), ("TOPPADDING", (0, 0), (-1, -1), 8),
                             ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
    story.append(box)

    # ---- findings
    findings = report.get("findings") or []
    if findings:
        story.append(_p("Key findings", "h2"))
    for i, f in enumerate(findings, 1):
        label, col = KIND_STYLE.get(f.get("kind", "insight"), KIND_STYLE["insight"])
        ev = "  ".join(_chip(e, INDIGO) for e in f.get("evidence", []))
        parts = [Paragraph(f"{_chip(label.upper(), col)}", S["small"]),
                 Paragraph(f"{i}. {escape(f.get('headline', ''))}", S["headline"]), Spacer(1, 2),
                 _p(f.get("detail", "")), Spacer(1, 3),
                 Paragraph(f'<font color="#64748B">Evidence:</font> {ev or "<i>none cited</i>"}', S["small"])]
        if f.get("ungrounded_numbers"):
            parts.append(Paragraph(_chip("Unverified - not found in any query result: " + ", ".join(f["ungrounded_numbers"]),
                                         AMBER), S["small"]))
        for cid in f.get("chart_ids", []):
            if cid in charts:
                png = render_chart_png(charts[cid])
                parts += [Spacer(1, 4), Paragraph(f"<b>{escape(charts[cid]['title'])}</b> "
                                                  f'<font color="#64748B">({cid}, from {charts[cid]["query_id"]})</font>',
                                                  S["small"]),
                          Image(io.BytesIO(png), width=width, height=width * 3.2 / 7.2)]
        story += [KeepTogether(parts), Spacer(1, 10)]

    # ---- charts not attached to a finding
    used = {c for f in findings for c in f.get("chart_ids", [])}
    for cid, c in charts.items():
        if cid not in used:
            story += [KeepTogether([Paragraph(f"<b>{escape(c['title'])}</b> "
                                              f'<font color="#64748B">({cid}, from {c["query_id"]})</font>', S["small"]),
                                    Image(io.BytesIO(render_chart_png(c)), width=width, height=width * 3.2 / 7.2)]),
                      Spacer(1, 8)]

    def bullets(title: str, items: list[str]) -> None:
        if items:
            story.append(_p(title, "h2"))
            for it in items:
                story.append(Paragraph(f"•&nbsp;&nbsp;{escape(it)}", S["body"]))
                story.append(Spacer(1, 3))

    bullets("Recommendations", [r["text"] + (f"  ({', '.join(r['evidence'])})" if r.get("evidence") else "")
                                for r in report.get("recommendations") or []])
    bullets("Data quality notes", report.get("data_quality_notes") or [])
    bullets("Limitations", report.get("limitations") or [])

    # ---- appendix: evidence
    cited = []
    for f in findings:
        cited += [e for e in f.get("evidence", []) if e.startswith("Q")]
    cited += [c["query_id"] for c in charts.values()]
    cited = list(dict.fromkeys(cited))
    if cited:
        story += [PageBreak(), _p("Appendix: evidence", "h2"),
                  _p("Each query below ran read-only against the dataset. Findings cite these ids.", "small"),
                  Spacer(1, 6)]
    for qid in cited:
        q = queries.get(qid)
        if not q:
            continue
        rows = q.get("rows", [])[:8]
        cols = q.get("columns", [])[:8]
        block = [Paragraph(f"<b>{qid}</b> · {escape(q.get('purpose', ''))}", S["body"]), Spacer(1, 2),
                 Paragraph(escape(q.get("sql", "")).replace("\n", "<br/>"), S["code"]), Spacer(1, 3)]
        if cols:
            data = [[Paragraph(f"<b>{escape(c)}</b>", S["cell"]) for c in cols]] + [
                [Paragraph(escape(_cell(v)), S["cell"]) for v in r[:8]] for r in rows]
            tb = Table(data, colWidths=[width / len(cols)] * len(cols), repeatRows=1)
            tb.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), SOFT), ("GRID", (0, 0), (-1, -1), 0.4, LINE),
                                    ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
            block.append(tb)
            more = len(q.get("rows", [])) - len(rows)
            if more > 0:
                block.append(_p(f"… {more} more rows", "small"))
        story += [KeepTogether(block), Spacer(1, 10)]

    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buf.getvalue()
