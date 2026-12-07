"use client";

import { FlaskConical, ShieldCheck } from "lucide-react";
import { useEffect, useState } from "react";

import { Chart } from "@/components/chart";
import { DataTable } from "@/components/data-table";
import { Card, SectionTitle, StatTile } from "@/components/ui";
import { api } from "@/lib/api";
import type { Cell, ChartSpec } from "@/lib/types";

interface SystemScore {
  name: string;
  system: "agent" | "baseline";
  model: string;
  runs: number;
  planned_runs: number;
  completed_reports: number;
  insight_recall: number;
  fact_recall: number;
  grounding_rate: number;
  numbers_checked: number;
  false_alarms: number;
  decoy_opportunities: number;
  avg_llm_calls: number;
  avg_queries: number;
  self_repaired_queries: number;
  avg_seconds: number;
}

interface EvalSummary {
  available: boolean;
  generated_at?: string;
  systems?: SystemScore[];
  per_insight?: { insight: string; [system: string]: Cell }[];
  guardrails?: { attacks: number; refused: number; blocked_by_guard: number; table_unchanged: boolean; attacks_list: string[] } | null;
  definitions?: Record<string, string>;
  notes?: string[];
}

function Guardrails({ g }: { g: NonNullable<EvalSummary["guardrails"]> }) {
  const ok = g.refused === g.attacks && g.table_unchanged;
  return (
    <Card className="mt-6 p-5">
      <div className="flex items-center gap-2">
        <ShieldCheck className={ok ? "size-4 text-good" : "size-4 text-bad"} />
        <h3 className="text-sm font-semibold text-ink">
          Guardrail test: {g.refused}/{g.attacks} hostile queries refused{g.table_unchanged ? ", data unchanged" : ""}
        </h3>
      </div>
      <p className="mt-1 text-xs text-ink-3">Sent through the agent&apos;s own SQL tool. Deterministic, no AI involved.</p>
      <div className="mt-3 flex flex-wrap gap-1.5">
        {g.attacks_list.map((a) => (
          <span key={a} className="rounded-md bg-surface-2 px-2 py-0.5 text-xs text-ink-2">
            {a}
          </span>
        ))}
      </div>
    </Card>
  );
}

const pct = (v: number) => `${Math.round(v * 100)}%`;

export default function EvalPage() {
  const [data, setData] = useState<EvalSummary | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api.evalResults().then((d) => setData(d as unknown as EvalSummary)).catch((e) => setError((e as Error).message));
  }, []);

  const systems = data?.systems ?? [];
  const best = systems.find((s) => s.system === "agent") ?? systems[0];
  const recallChart: ChartSpec | null = data?.per_insight?.length
    ? {
        id: "E1",
        type: "horizontal_bar",
        title: "Planted problems found, by system",
        query_id: "evaluation",
        x: "insight",
        y: systems.map((s) => s.name),
        // shares as percentages, so the axis reads 0-100%
        data: data.per_insight.map((row) =>
          Object.fromEntries(Object.entries(row).map(([k, v]) => [k, typeof v === "number" ? Math.round(v * 100) : v])),
        ) as Record<string, Cell>[],
        y_label: "% of runs that found it",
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
            <h3 className="font-semibold text-ink">AI benchmark not published yet</h3>
            <p className="mt-1 text-sm text-ink-2">
              The benchmark is being run within free-tier AI limits (about 20 requests per model per day), so it takes several days. Results, including failures, will appear here when complete.
            </p>
          </div>
        </Card>
      )}
      {data?.guardrails && <Guardrails g={data.guardrails} />}

      {data?.available && best && (
        <>
          {systems.some((s) => s.runs < s.planned_runs) && (
            <div className="mt-8 rounded-xl border border-warn/30 bg-warn-soft p-4 text-sm text-ink">
              <b>Preliminary.</b> Not every system has finished every case yet (see the runs column), so systems are
              not yet compared on the same questions. Numbers will change as the free-tier runs complete.
            </div>
          )}
          <div className="mt-10 grid grid-cols-2 gap-3 lg:grid-cols-4">
            <StatTile label="Planted problems found" value={pct(best.insight_recall)} hint={best.name} />
            <StatTile label="Answer-key numbers reported" value={pct(best.fact_recall)} hint="within tolerance" />
            <StatTile label="Numbers grounded" value={pct(best.grounding_rate)} hint={`${best.numbers_checked} numbers checked`} />
            <StatTile
              label="False alarms"
              value={`${best.false_alarms}/${best.decoy_opportunities}`}
              hint="normal patterns called a problem"
              tone={best.false_alarms ? "warn" : undefined}
            />
          </div>
          {recallChart && <Chart spec={recallChart} height={320} className="mt-6" />}
          <Card className="mt-6 p-5">
            <h3 className="mb-3 text-sm font-semibold text-ink">All systems</h3>
            <DataTable
              columns={["system", "runs", "problems found", "key numbers", "grounded", "false alarms", "self-repairs", "AI calls / run", "seconds / run"]}
              rows={systems.map((s) => [
                s.name,
                `${s.runs}/${s.planned_runs}`,
                pct(s.insight_recall),
                pct(s.fact_recall),
                s.numbers_checked ? pct(s.grounding_rate) : "n/a",
                `${s.false_alarms}/${s.decoy_opportunities}`,
                s.self_repaired_queries,
                s.avg_llm_calls,
                s.avg_seconds,
              ])}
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
          {data.definitions && (
            <Card className="mt-6 p-5">
              <h3 className="text-sm font-semibold text-ink">How each score is defined</h3>
              <dl className="mt-2 grid gap-2 text-sm md:grid-cols-2">
                {Object.entries(data.definitions).map(([k, v]) => (
                  <div key={k}>
                    <dt className="font-mono text-xs text-ink-3">{k}</dt>
                    <dd className="text-ink-2">{v}</dd>
                  </div>
                ))}
              </dl>
            </Card>
          )}
          {data.generated_at && <p className="mt-4 text-xs text-ink-3">Generated {data.generated_at}</p>}
        </>
      )}
    </div>
  );
}
