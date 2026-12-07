"""Render a ChartSpec (from the ledger) to a PNG with matplotlib, for the PDF report.

The website draws the same specs interactively (ECharts); this is the static version.
"""
from __future__ import annotations

import io
from collections import OrderedDict
from typing import Any

import matplotlib

matplotlib.use("Agg")  # no display needed (servers, CI)
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

PALETTE = ["#4F46E5", "#0EA5E9", "#F59E0B", "#10B981", "#EF4444", "#8B5CF6", "#EC4899", "#64748B"]
INK, MUTED, GRID = "#0F172A", "#64748B", "#E2E8F0"


def _fmt(v: float, _pos: Any = None) -> str:
    a = abs(v)
    if a >= 1e9:
        return f"{v / 1e9:.1f}B"
    if a >= 1e6:
        return f"{v / 1e6:.1f}M"
    if a >= 1e3:
        return f"{v / 1e3:.0f}k"
    return f"{v:g}"


def _series(spec: dict[str, Any]) -> tuple[list[Any], OrderedDict[str, list[float | None]]]:
    """Return x categories and {series_name: values} for wide or long data."""
    data, x, ys, by = spec["data"], spec["x"], spec["y"], spec.get("series")
    xs: list[Any] = list(OrderedDict.fromkeys(str(r[x]) for r in data))
    out: OrderedDict[str, list[float | None]] = OrderedDict()
    if by:
        y = ys[0]
        groups = list(OrderedDict.fromkeys(str(r[by]) for r in data))
        lookup = {(str(r[x]), str(r[by])): r[y] for r in data}
        for g in groups:
            out[g] = [lookup.get((xv, g)) for xv in xs]
    else:
        lookup_rows = {str(r[x]): r for r in data}
        for y in ys:
            out[y] = [lookup_rows[xv][y] if xv in lookup_rows else None for xv in xs]
    return xs, out


def render_chart_png(spec: dict[str, Any], width_in: float = 7.2, height_in: float = 3.2, dpi: int = 160) -> bytes:
    fig, ax = plt.subplots(figsize=(width_in, height_in), dpi=dpi)
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8})
    kind = spec["type"]
    try:
        if kind == "pie":
            labels = [str(r[spec["x"]]) for r in spec["data"]]
            vals = [float(r[spec["y"][0]] or 0) for r in spec["data"]]
            ax.pie(vals, labels=labels, colors=PALETTE[: len(vals)], autopct="%1.0f%%", startangle=90,
                   wedgeprops={"linewidth": 1, "edgecolor": "white", "width": 0.45},
                   textprops={"color": INK, "fontsize": 8})
            ax.axis("equal")
        elif kind == "scatter":
            for i, y in enumerate(spec["y"]):
                ax.scatter([r[spec["x"]] for r in spec["data"]], [r[y] for r in spec["data"]], s=14,
                           color=PALETTE[i % len(PALETTE)], alpha=0.8, label=y)
        else:
            xs, series = _series(spec)
            n = len(series)
            idx = list(range(len(xs)))
            if kind == "line":
                for i, (name, vals) in enumerate(series.items()):
                    ax.plot(idx, [v if v is not None else float("nan") for v in vals], marker="o", markersize=2.5,
                            linewidth=1.8, color=PALETTE[i % len(PALETTE)], label=name)
            elif kind in ("bar", "horizontal_bar"):
                w = 0.8 / max(n, 1)
                for i, (name, vals) in enumerate(series.items()):
                    pos = [p - 0.4 + w / 2 + i * w for p in idx]
                    vv = [v or 0 for v in vals]
                    if kind == "bar":
                        ax.bar(pos, vv, width=w, color=PALETTE[i % len(PALETTE)], label=name)
                    else:
                        ax.barh(pos, vv, height=w, color=PALETTE[i % len(PALETTE)], label=name)
            elif kind == "stacked_bar":
                bottom = [0.0] * len(xs)
                for i, (name, vals) in enumerate(series.items()):
                    vv = [float(v or 0) for v in vals]
                    ax.bar(idx, vv, bottom=bottom, width=0.7, color=PALETTE[i % len(PALETTE)], label=name)
                    bottom = [b + v for b, v in zip(bottom, vv)]
            labels = xs
            step = max(1, len(labels) // 12)
            ticks = idx[::step]
            if kind == "horizontal_bar":
                ax.set_yticks(ticks, [labels[i] for i in ticks])
                ax.xaxis.set_major_formatter(FuncFormatter(_fmt))
                ax.invert_yaxis()
            else:
                ax.set_xticks(ticks, [labels[i] for i in ticks], rotation=30 if len(labels) > 6 else 0,
                              ha="right" if len(labels) > 6 else "center")
                ax.yaxis.set_major_formatter(FuncFormatter(_fmt))
        if kind != "pie":
            for side in ("top", "right"):
                ax.spines[side].set_visible(False)
            for side in ("left", "bottom"):
                ax.spines[side].set_color(GRID)
            ax.grid(axis="x" if kind == "horizontal_bar" else "y", color=GRID, linewidth=0.6)
            ax.set_axisbelow(True)
            ax.tick_params(colors=MUTED, length=0)
            ax.set_xlabel(spec.get("x_label") or "", color=MUTED)
            ax.set_ylabel(spec.get("y_label") or "", color=MUTED)
            handles, _ = ax.get_legend_handles_labels()
            if len(handles) > 1:
                ax.legend(frameon=False, fontsize=7, ncol=min(4, len(handles)), loc="upper left",
                          bbox_to_anchor=(0, 1.12))
        fig.tight_layout()
        buf = io.BytesIO()
        fig.savefig(buf, format="png", facecolor="white")
        return buf.getvalue()
    finally:
        plt.close(fig)
