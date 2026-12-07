"use client";

import { FlaskConical } from "lucide-react";
import { useEffect, useState } from "react";

import { Chart } from "@/components/chart";
import { DataTable } from "@/components/data-table";
import { Card, SectionTitle, StatTile } from "@/components/ui";
import { api } from "@/lib/api";
import type { Cell, ChartSpec } from "@/lib/types";

interface EvalSummary {
  available: boolean;
  generated_at?: string;
  systems?: { name: string; model: string; insight_recall: number; numeric_accuracy: number; grounding_rate: number; false_alarms: number; avg_llm_calls: number; avg_seconds: number; runs: number }[];
  per_insight?: { insight: string; [system: string]: Cell }[];
  notes?: string[];
}

const pct = (v: number) => `${Math.round(v * 100)}%`;

export default function EvalPage() {
  const [data, setData] = useState<EvalSummary | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api.evalResults().then((d) => setData(d as unknown as EvalSummary)).catch((e) => setError((e as Error).message));
  }, []);

  const systems = data?.systems ?? [];
  const best = systems[systems.length - 1];
  const recallChart: ChartSpec | null = data?.per_insight?.length
    ? {
        id: "E1",
        type: "horizontal_bar",
        title: "Planted problems found, by system",
        query_id: "evaluation",
        x: "insight",
        y: systems.map((s) => s.name),
        data: data.per_insight as Record<string, Cell>[],
        y_label: "share of runs that found it",
      }
    : null;

  return (
    <div className="mx-auto max-w-6xl px-4 py-12 sm:px-6">
      <SectionTitle eyebrow="Evaluation" title="How well does it actually work?">
        Synthetic datasets with problems planted on purpose (a regional drop caused by an ended discount, duplicate orders, a pricing error, a returns spike,
        missing values, and a seasonal peak that is <i>not</i> a problem). Each has an answer key computed by SQL, so scoring is done by code, not by another AI.
      </SectionTitle>

      {error && <div className="mt-8 rounded-xl border border-bad/30 bg-bad-soft p-4 text-sm text-ink">{error}</div>}
      {!data && !error && <div className="mt-8 h-40 animate-pulse rounded-2xl bg-surface-2" />}

      {data && !data.available && (
        <Card className="mt-10 flex gap-4 p-6">
          <FlaskConical className="mt-0.5 size-5 shrink-0 text-accent" />
          <div>
            <h3 className="font-semibold text-ink">Evaluation not published yet</h3>
            <p className="mt-1 text-sm text-ink-2">
              The benchmark is being run within free-tier AI limits (about 20 requests per model per day), so it takes several days. Results, including failures, will appear here when complete.
            </p>
          </div>
        </Card>
      )}

      {data?.available && best && (
        <>
          <div className="mt-10 grid grid-cols-2 gap-3 lg:grid-cols-4">
            <StatTile label="Planted insights found" value={pct(best.insight_recall)} hint={best.name} />
            <StatTile label="Numbers exactly right" value={pct(best.numeric_accuracy)} hint="vs answer key" />
            <StatTile label="Numbers grounded" value={pct(best.grounding_rate)} hint="traced to a query" />
            <StatTile label="Avg AI calls per run" value={best.avg_llm_calls.toFixed(1)} hint={`${best.avg_seconds.toFixed(0)} s per run`} />
          </div>
          {recallChart && <Chart spec={recallChart} height={320} className="mt-6" />}
          <Card className="mt-6 p-5">
            <h3 className="mb-3 text-sm font-semibold text-ink">All systems</h3>
            <DataTable
              columns={["system", "model", "runs", "insight recall", "numbers exact", "grounded", "false alarms", "AI calls", "seconds"]}
              rows={systems.map((s) => [s.name, s.model, s.runs, pct(s.insight_recall), pct(s.numeric_accuracy), pct(s.grounding_rate), s.false_alarms, s.avg_llm_calls, s.avg_seconds])}
            />
          </Card>
          {data.notes?.length ? (
            <Card className="mt-6 p-5">
              <h3 className="text-sm font-semibold text-ink">Notes & limitations</h3>
              <ul className="mt-2 space-y-1.5 text-sm text-ink-2">
                {data.notes.map((n) => (
                  <li key={n}>• {n}</li>
                ))}
              </ul>
            </Card>
          ) : null}
          {data.generated_at && <p className="mt-4 text-xs text-ink-3">Generated {data.generated_at}</p>}
        </>
      )}
    </div>
  );
}
