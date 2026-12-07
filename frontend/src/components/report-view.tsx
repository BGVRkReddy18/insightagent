"use client";

import { CircleCheck, FileDown, Lightbulb, ShieldCheck, TriangleAlert, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";

import { Chart } from "@/components/chart";
import { DataTable } from "@/components/data-table";
import { SqlBlock } from "@/components/sql";
import { Badge, StatTile } from "@/components/ui";
import { cn, fmtSeconds } from "@/lib/format";
import type { RunView } from "@/lib/run-state";
import type { Finding } from "@/lib/types";

const KIND: Record<Finding["kind"], { label: string; tone: "accent" | "warn" | "neutral" }> = {
  insight: { label: "Insight", tone: "accent" },
  data_quality: { label: "Data quality", tone: "warn" },
  normal_pattern: { label: "Normal pattern", tone: "neutral" },
};

function EvidenceChip({ id, onOpen }: { id: string; onOpen: (id: string) => void }) {
  return (
    <button
      onClick={() => onOpen(id)}
      className="inline-flex items-center gap-1 rounded-md border border-line bg-surface px-1.5 py-0.5 font-mono text-[11px] font-medium text-accent transition hover:border-accent hover:bg-accent-soft"
      title="Show the query behind this"
    >
      {id}
    </button>
  );
}

/** Side panel with the exact query (or check) behind a number. */
function EvidenceDrawer({ id, run, onClose }: { id: string | null; run: RunView; onClose: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  const q = id ? run.queries[id] : undefined;
  const c = id ? run.checks[id] : undefined;
  return (
    <AnimatePresence>
      {id && (
        <>
          <motion.div className="fixed inset-0 z-50 bg-black/30" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose} />
          <motion.aside
            role="dialog"
            aria-label={`Evidence ${id}`}
            className="fixed inset-y-0 right-0 z-50 flex w-full max-w-xl flex-col border-l border-line bg-surface shadow-2xl"
            initial={{ x: "100%" }}
            animate={{ x: 0 }}
            exit={{ x: "100%" }}
            transition={{ type: "spring", damping: 30, stiffness: 300 }}
          >
            <div className="flex items-center gap-2 border-b border-line px-5 py-4">
              <span className="font-mono text-sm font-semibold text-accent">{id}</span>
              <span className="text-sm text-ink-2">Evidence</span>
              <button onClick={onClose} className="ml-auto rounded-lg p-1.5 text-ink-3 hover:bg-surface-2 hover:text-ink" aria-label="Close">
                <X className="size-4" />
              </button>
            </div>
            <div className="flex-1 space-y-4 overflow-y-auto p-5">
              {q && (
                <>
                  <div>
                    <div className="text-xs text-ink-3">Why the agent ran it</div>
                    <div className="mt-1 text-sm text-ink">{q.purpose}</div>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    <Badge tone="good">read-only</Badge>
                    <Badge>
                      {q.row_count ?? q.rows.length} rows · {q.elapsed_ms} ms
                    </Badge>
                    {q.repair_of && <Badge tone="warn">auto-repaired {q.repair_of}</Badge>}
                  </div>
                  <SqlBlock sql={q.sql} maxHeight={320} />
                  <DataTable columns={q.columns} rows={q.rows} maxHeight={420} />
                  {(q.truncated || (q.row_count ?? 0) > q.rows.length) && (
                    <p className="text-xs text-ink-3">Showing the first {q.rows.length} rows that were streamed to the page.</p>
                  )}
                </>
              )}
              {c && (
                <div className="space-y-2">
                  <div className="text-sm text-ink">{c.description}</div>
                  <Badge tone={c.passed ? "good" : "warn"}>{c.passed ? "passed" : "failed"}</Badge>
                  <div className="font-mono text-xs text-ink-2">{c.detail}</div>
                </div>
              )}
              {!q && !c && <p className="text-sm text-ink-3">This evidence id is not in the run.</p>}
            </div>
          </motion.aside>
        </>
      )}
    </AnimatePresence>
  );
}

export function ReportView({ run, runId }: { run: RunView; runId?: string }) {
  const [openId, setOpenId] = useState<string | null>(null);
  const r = run.report;
  if (!r) return null;
  const g = run.grounding;
  const st = run.stats;
  const allGrounded = g ? g.grounded === g.checked : true;
  const unattached = Object.values(run.charts).filter((c) => !r.findings.some((f) => f.chart_ids.includes(c.id)));

  return (
    <article className="space-y-6">
      <header className="flex flex-wrap items-start gap-4">
        <div className="min-w-0 flex-1">
          <div className="text-xs font-semibold uppercase tracking-wider text-accent">Report</div>
          <h2 className="mt-1 text-2xl font-semibold tracking-tight text-ink">{r.title}</h2>
          <p className="mt-1 text-sm text-ink-3">
            {run.dataset} · {run.provider}/{run.model}
          </p>
        </div>
        {runId && !r.partial && (
          <a
            href={`${process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"}/api/runs/${runId}/report.pdf`}
            className="inline-flex h-9 items-center gap-2 rounded-lg border border-line-strong bg-surface px-3 text-sm font-medium text-ink transition hover:bg-surface-2"
          >
            <FileDown className="size-4" /> Download PDF
          </a>
        )}
      </header>

      {r.partial && (
        <div className="flex gap-3 rounded-xl border border-warn/30 bg-warn-soft p-4 text-sm text-ink">
          <TriangleAlert className="mt-0.5 size-4 shrink-0 text-warn" />
          <div>
            <div className="font-medium">Incomplete run</div>
            <div className="text-ink-2">{r.summary}</div>
          </div>
        </div>
      )}

      {!r.partial && (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            {g && g.checked > 0 ? (
              <StatTile
                label="Numbers verified"
                value={`${g.grounded}/${g.checked}`}
                hint={allGrounded ? "all traced to a query" : `${g.checked - g.grounded} flagged below`}
                tone={allGrounded ? "good" : "warn"}
              />
            ) : (
              <StatTile label="Numbers verified" value="none" hint="no numbers in the text to check" />
            )}
            <StatTile label="Queries run" value={st?.queries ?? run.queryOrder.length} hint={st ? `${st.repaired_queries} self-repaired · ${st.blocked_queries} blocked` : undefined} />
            <StatTile
              label="Checks"
              value={st && st.checks ? `${st.checks - st.checks_failed}/${st.checks}` : "none"}
              hint={st && st.checks ? "parts add up to totals" : "no total was cross-checked"}
              tone={st && st.checks_failed ? "warn" : undefined}
            />
            <StatTile label="Time · AI calls" value={st ? fmtSeconds(st.seconds) : fmtSeconds(run.elapsed)} hint={st ? `${st.llm_calls} AI calls` : undefined} />
          </div>

          <div className="rounded-xl border-l-[3px] border-accent bg-surface-2 p-5 text-[15px] leading-relaxed text-ink">{r.summary}</div>
        </>
      )}

      {r.findings.length > 0 && (
        <section>
          <h3 className="mb-3 text-sm font-semibold text-ink">Key findings</h3>
          <ol className="space-y-4">
            {r.findings.map((f, i) => (
              <li key={i} className="rounded-2xl border border-line bg-surface p-5">
                <div className="flex items-center gap-2">
                  <span className="flex size-6 items-center justify-center rounded-full bg-surface-2 text-xs font-semibold text-ink-2">{i + 1}</span>
                  <Badge tone={KIND[f.kind].tone}>{KIND[f.kind].label}</Badge>
                </div>
                <h4 className="mt-3 text-base font-semibold leading-snug text-ink">{f.headline}</h4>
                <p className="mt-1.5 text-sm leading-relaxed text-ink-2">{f.detail}</p>
                <div className="mt-3 flex flex-wrap items-center gap-1.5 text-xs text-ink-3">
                  <ShieldCheck className="size-3.5" /> Evidence:
                  {f.evidence.length ? f.evidence.map((e) => <EvidenceChip key={e} id={e} onOpen={setOpenId} />) : <span className="italic">none cited</span>}
                </div>
                {f.ungrounded_numbers.length > 0 && (
                  <div className="mt-2 flex items-start gap-1.5 rounded-lg bg-warn-soft px-2.5 py-1.5 text-xs text-ink">
                    <TriangleAlert className="mt-0.5 size-3.5 shrink-0 text-warn" />
                    <span>
                      <b>Not found in any query result:</b> {Array.from(new Set(f.ungrounded_numbers)).join(", ")}. The agent likely computed these itself; treat them with care.
                    </span>
                  </div>
                )}
                {f.chart_ids.map((cid) => run.charts[cid] && <Chart key={cid} spec={run.charts[cid]} className="mt-4" />)}
              </li>
            ))}
          </ol>
        </section>
      )}

      {unattached.length > 0 && (
        <section className="grid gap-4 lg:grid-cols-2">
          {unattached.map((c) => (
            <Chart key={c.id} spec={c} />
          ))}
        </section>
      )}

      {r.recommendations.length > 0 && (
        <section>
          <h3 className="mb-3 text-sm font-semibold text-ink">Recommendations</h3>
          <ul className="space-y-2">
            {r.recommendations.map((rec, i) => (
              <li key={i} className="flex gap-3 rounded-xl border border-line bg-surface p-4 text-sm text-ink">
                <Lightbulb className="mt-0.5 size-4 shrink-0 text-accent" />
                <div className="flex-1">
                  {rec.text}
                  {rec.evidence.length > 0 && (
                    <span className="ml-2 inline-flex gap-1 align-middle">
                      {rec.evidence.map((e) => (
                        <EvidenceChip key={e} id={e} onOpen={setOpenId} />
                      ))}
                    </span>
                  )}
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      {(r.data_quality_notes.length > 0 || r.limitations.length > 0) && (
        <section className="grid gap-4 md:grid-cols-2">
          {[
            { title: "Data quality notes", items: r.data_quality_notes },
            { title: "Limitations", items: r.limitations },
          ].map(
            (b) =>
              b.items.length > 0 && (
                <div key={b.title} className="rounded-xl border border-line bg-surface p-4">
                  <h3 className="text-sm font-semibold text-ink">{b.title}</h3>
                  <ul className="mt-2 space-y-1.5 text-sm text-ink-2">
                    {b.items.map((it, i) => (
                      <li key={i} className="flex gap-2">
                        <CircleCheck className={cn("mt-0.5 size-3.5 shrink-0 text-ink-3")} />
                        {it}
                      </li>
                    ))}
                  </ul>
                </div>
              ),
          )}
        </section>
      )}

      <EvidenceDrawer id={openId} run={run} onClose={() => setOpenId(null)} />
    </article>
  );
}
