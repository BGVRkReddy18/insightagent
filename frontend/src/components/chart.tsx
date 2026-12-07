"use client";

// Renders an agent ChartSpec with Apache ECharts, following the data-viz rules:
// validated categorical palette in fixed order, one y-axis, thin marks (bars <= 24px, 4px rounded
// data-ends, 2px lines, >= 8px markers with a surface ring), hairline solid grid, legend only for
// >= 2 series, crosshair/hover tooltips, light & dark steps read from CSS variables, and a
// table-view twin so no value is tooltip-only.

import { useEffect, useMemo, useRef, useState } from "react";
import type { EChartsOption } from "echarts";

import { DataTable } from "@/components/data-table";
import { cn, fmtCompact } from "@/lib/format";
import type { Cell, ChartSpec } from "@/lib/types";

function cssVar(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

function readTheme() {
  return {
    surface: cssVar("--chart-surface"),
    ink: cssVar("--chart-ink"),
    ink2: cssVar("--chart-ink-2"),
    grid: cssVar("--chart-grid"),
    axis: cssVar("--chart-axis"),
    series: [1, 2, 3, 4, 5, 6, 7, 8].map((i) => cssVar(`--series-${i}`)),
  };
}

type Theme = ReturnType<typeof readTheme>;

function toNum(v: Cell): number | null {
  if (typeof v === "number") return v;
  if (typeof v === "string" && v.trim() !== "" && !Number.isNaN(Number(v))) return Number(v);
  return null;
}

/** x categories + named series (wide: one per y column; long: one per value of `series`). */
function seriesOf(spec: ChartSpec): { xs: string[]; series: { name: string; values: (number | null)[] }[] } {
  const xs = Array.from(new Set(spec.data.map((d) => String(d[spec.x]))));
  if (spec.series) {
    const y = spec.y[0];
    const groups = Array.from(new Set(spec.data.map((d) => String(d[spec.series as string]))));
    const lookup = new Map(spec.data.map((d) => [`${d[spec.x]}\u0000${d[spec.series as string]}`, toNum(d[y])]));
    return { xs, series: groups.map((g) => ({ name: g, values: xs.map((x) => lookup.get(`${x}\u0000${g}`) ?? null) })) };
  }
  const byX = new Map(spec.data.map((d) => [String(d[spec.x]), d]));
  return { xs, series: spec.y.map((y) => ({ name: y, values: xs.map((x) => toNum(byX.get(x)?.[y] ?? null)) })) };
}

const MAX_SERIES = 8;

export function buildOption(spec: ChartSpec, th: Theme): EChartsOption {
  const axisLabel = { color: th.ink2, fontSize: 11 };
  const tooltipBase = {
    backgroundColor: th.surface,
    borderColor: th.grid,
    textStyle: { color: th.ink, fontSize: 12 },
    extraCssText: "box-shadow: 0 8px 24px rgba(0,0,0,.12); border-radius: 10px;",
    valueFormatter: (v: unknown) => (typeof v === "number" ? v.toLocaleString("en-US", { maximumFractionDigits: 2 }) : String(v)),
  };

  if (spec.type === "pie") {
    const y = spec.y[0];
    return {
      color: th.series,
      tooltip: { ...tooltipBase, trigger: "item" },
      legend: { bottom: 0, textStyle: { color: th.ink2 }, icon: "circle", itemWidth: 8, itemHeight: 8 },
      series: [
        {
          type: "pie",
          radius: ["48%", "72%"],
          center: ["50%", "45%"],
          padAngle: 1,
          itemStyle: { borderRadius: 4, borderColor: th.surface, borderWidth: 2 },
          label: { color: th.ink2, formatter: "{d}%" },
          data: spec.data.slice(0, MAX_SERIES).map((d) => ({ name: String(d[spec.x]), value: toNum(d[y]) ?? 0 })),
        },
      ],
    };
  }

  if (spec.type === "scatter") {
    return {
      color: th.series,
      grid: { left: 8, right: 16, top: spec.y.length > 1 ? 36 : 16, bottom: 8, containLabel: true },
      tooltip: { ...tooltipBase, trigger: "item" },
      legend: spec.y.length > 1 ? { top: 0, left: 0, textStyle: { color: th.ink2 }, icon: "circle" } : undefined,
      xAxis: { type: "value", name: spec.x_label, nameLocation: "middle", nameGap: 28, nameTextStyle: { color: th.ink2 }, axisLabel, splitLine: { lineStyle: { color: th.grid } }, axisLine: { lineStyle: { color: th.axis } } },
      yAxis: { type: "value", axisLabel: { ...axisLabel, formatter: (v: number) => fmtCompact(v) }, splitLine: { lineStyle: { color: th.grid } } },
      series: spec.y.slice(0, 3).map((y) => ({
        name: y,
        type: "scatter",
        symbolSize: 9,
        itemStyle: { borderColor: th.surface, borderWidth: 2 },
        data: spec.data.map((d) => [toNum(d[spec.x]), toNum(d[y])]),
      })),
    };
  }

  const { xs, series } = seriesOf(spec);
  const shown = series.slice(0, MAX_SERIES);
  const horizontal = spec.type === "horizontal_bar";
  const isBar = spec.type !== "line";
  const stacked = spec.type === "stacked_bar";
  const multi = shown.length > 1;
  const catAxis = {
    type: "category" as const,
    data: xs,
    axisLabel: { ...axisLabel, hideOverlap: true },
    axisLine: { lineStyle: { color: th.axis } },
    axisTick: { show: false },
    name: horizontal ? undefined : spec.x_label,
    nameLocation: "middle" as const,
    nameGap: 30,
    nameTextStyle: { color: th.ink2 },
  };
  const valAxis = {
    type: "value" as const,
    axisLabel: { ...axisLabel, formatter: (v: number) => fmtCompact(v) },
    splitLine: { lineStyle: { color: th.grid, type: "solid" as const } },
    name: multi ? undefined : spec.y_label,
    nameLocation: horizontal ? ("middle" as const) : ("end" as const),
    nameGap: horizontal ? 28 : 12,
    nameTextStyle: { color: th.ink2, align: horizontal ? ("center" as const) : ("left" as const) },
  };

  return {
    color: th.series,
    animationDuration: 500,
    grid: { left: 8, right: isBar ? 24 : 56, top: multi ? 40 : 28, bottom: (spec.x_label && !horizontal) || (horizontal && !multi && spec.y_label) ? 28 : 8, containLabel: true },
    legend: multi ? { top: 0, left: 0, textStyle: { color: th.ink2 }, icon: isBar ? "roundRect" : "circle", itemWidth: 10, itemHeight: 10 } : undefined,
    tooltip: { ...tooltipBase, trigger: "axis", axisPointer: { type: isBar ? "shadow" : "line", lineStyle: { color: th.axis }, shadowStyle: { color: "rgba(127,127,127,0.08)" } } },
    xAxis: horizontal ? valAxis : catAxis,
    yAxis: horizontal ? { ...catAxis, inverse: true } : valAxis,
    series: shown.map((sr, i) =>
      isBar
        ? {
            name: sr.name,
            type: "bar" as const,
            data: sr.values,
            stack: stacked ? "total" : undefined,
            barMaxWidth: 24,
            barGap: "8%",
            itemStyle: {
              borderRadius: stacked && i < shown.length - 1 ? 0 : horizontal ? [0, 4, 4, 0] : [4, 4, 0, 0],
              borderColor: th.surface,
              borderWidth: stacked ? 1 : 0,
            },
            emphasis: { focus: "series" as const },
          }
        : {
            name: sr.name,
            type: "line" as const,
            data: sr.values,
            smooth: false,
            showSymbol: xs.length <= 16,
            symbolSize: 8,
            lineStyle: { width: 2, cap: "round" as const, join: "round" as const },
            itemStyle: { borderColor: th.surface, borderWidth: 2 },
            areaStyle: shown.length === 1 ? { opacity: 0.08 } : undefined,
            // direct-label only the endpoint (sparse labelling), and only for <= 4 series
            endLabel: shown.length <= 4 ? { show: true, color: th.ink2, fontSize: 11, formatter: (p: { value: unknown }) => (typeof p.value === "number" ? fmtCompact(p.value) : "") } : undefined,
            emphasis: { focus: "series" as const },
            connectNulls: false,
          },
    ),
  };
}

export function Chart({ spec, height = 280, className }: { spec: ChartSpec; height?: number; className?: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const [view, setView] = useState<"chart" | "table">("chart");
  const tableRows = useMemo(() => {
    const cols = [spec.x, ...spec.y, ...(spec.series ? [spec.series] : [])];
    return { cols, rows: spec.data.map((d) => cols.map((c) => d[c] ?? null)) };
  }, [spec]);

  useEffect(() => {
    if (view !== "chart" || !ref.current) return;
    let disposed = false;
    let chart: import("echarts").ECharts | undefined;
    let ro: ResizeObserver | undefined;
    let mo: MutationObserver | undefined;
    import("echarts").then((echarts) => {
      if (disposed || !ref.current) return;
      chart = echarts.init(ref.current, undefined, { renderer: "svg" });
      const paint = () => chart?.setOption(buildOption(spec, readTheme()), true);
      paint();
      ro = new ResizeObserver(() => chart?.resize());
      ro.observe(ref.current);
      // repaint when the theme toggles
      mo = new MutationObserver(paint);
      mo.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    });
    return () => {
      disposed = true;
      ro?.disconnect();
      mo?.disconnect();
      chart?.dispose();
    };
  }, [spec, view]);

  return (
    <figure className={cn("rounded-xl border border-line bg-surface", className)}>
      <figcaption className="flex items-start justify-between gap-3 px-4 pt-3">
        <div>
          <div className="text-sm font-medium text-ink">{spec.title}</div>
          <div className="text-xs text-ink-3">
            {spec.id} · from <span className="font-mono">{spec.query_id}</span>
          </div>
        </div>
        <div className="flex rounded-lg border border-line p-0.5 text-xs" role="tablist" aria-label="Chart or table">
          {(["chart", "table"] as const).map((v) => (
            <button
              key={v}
              role="tab"
              aria-selected={view === v}
              onClick={() => setView(v)}
              className={cn("rounded-md px-2 py-0.5 capitalize transition", view === v ? "bg-surface-2 text-ink" : "text-ink-3 hover:text-ink")}
            >
              {v}
            </button>
          ))}
        </div>
      </figcaption>
      {view === "chart" ? (
        <div ref={ref} style={{ height }} className="w-full px-2 pb-2" role="img" aria-label={spec.title} />
      ) : (
        <div className="px-4 pb-4 pt-2">
          <DataTable columns={tableRows.cols} rows={tableRows.rows} maxHeight={height} />
        </div>
      )}
    </figure>
  );
}
