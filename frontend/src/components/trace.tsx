"use client";

import { Ban, BarChart3, Brain, ChevronRight, CircleCheck, CircleX, FileText, Info, ListChecks, Search, TriangleAlert, Wrench } from "lucide-react";
import { motion } from "motion/react";
import { useState, type ReactNode } from "react";

import { DataTable } from "@/components/data-table";
import { SqlBlock } from "@/components/sql";
import { Badge, Spinner } from "@/components/ui";
import { cn } from "@/lib/format";
import type { RunView, Step } from "@/lib/run-state";

function Row({ icon, tone = "neutral", title, meta, children, defaultOpen = false, t }: {
  icon: ReactNode;
  tone?: "neutral" | "accent" | "good" | "warn" | "bad";
  title: ReactNode;
  meta?: ReactNode;
  children?: ReactNode;
  defaultOpen?: boolean;
  t: number;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const ring = {
    neutral: "bg-surface-2 text-ink-2",
    accent: "bg-accent-soft text-accent",
    good: "bg-good-soft text-good",
    warn: "bg-warn-soft text-warn",
    bad: "bg-bad-soft text-bad",
  }[tone];
  return (
    <motion.li initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25 }} className="relative pl-10">
      <span className={cn("absolute left-0 top-0.5 flex size-7 items-center justify-center rounded-lg", ring)}>{icon}</span>
      <button
        type="button"
        onClick={() => children && setOpen((o) => !o)}
        className={cn("flex w-full items-start gap-2 text-left", children ? "cursor-pointer" : "cursor-default")}
        aria-expanded={children ? open : undefined}
      >
        <div className="min-w-0 flex-1">
          <div className="text-sm text-ink">{title}</div>
          {meta && <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-ink-3">{meta}</div>}
        </div>
        <span className="shrink-0 pt-0.5 font-mono text-[11px] tabular-nums text-ink-3">{t.toFixed(1)}s</span>
        {children && <ChevronRight className={cn("mt-0.5 size-4 shrink-0 text-ink-3 transition", open && "rotate-90")} />}
      </button>
      {open && children && <div className="mt-3 space-y-3">{children}</div>}
    </motion.li>
  );
}

function StepRow({ step, run }: { step: Step; run: RunView }) {
  switch (step.kind) {
    case "plan":
    case "thought":
      return (
        <Row t={step.t} icon={<Brain className="size-3.5" />} tone="accent" title={step.kind === "plan" ? "Plan" : "Reasoning"} defaultOpen={step.kind === "plan"}>
          <div className="whitespace-pre-wrap rounded-lg bg-surface-2 p-3 text-[13px] leading-relaxed text-ink-2">{step.text.replace(/\*\*/g, "")}</div>
        </Row>
      );
    case "query": {
      const q = run.queries[step.id];
      if (!q) return null;
      const tone = q.status === "ok" ? (q.repair_of ? "warn" : "good") : q.status === "running" ? "neutral" : "bad";
      const icon =
        q.status === "running" ? <Spinner /> : q.status === "blocked" ? <Ban className="size-3.5" /> : q.status === "error" ? <CircleX className="size-3.5" /> : q.repair_of ? <Wrench className="size-3.5" /> : <Search className="size-3.5" />;
      return (
        <Row
          t={step.t}
          icon={icon}
          tone={tone}
          title={
            <>
              <span className="mr-1.5 font-mono text-xs font-semibold text-ink-2">{q.id}</span>
              {q.purpose || "Query"}
            </>
          }
          meta={
            <>
              {q.status === "ok" && (
                <span>
                  {q.row_count}
                  {q.truncated ? "+" : ""} rows · {q.elapsed_ms} ms
                </span>
              )}
              {q.repair_of && <Badge tone="warn">auto-repaired {q.repair_of}</Badge>}
              {q.status === "error" && <Badge tone="bad">failed, agent will retry</Badge>}
              {q.status === "blocked" && <Badge tone="bad">blocked by read-only guard</Badge>}
            </>
          }
        >
          <SqlBlock sql={q.sql} />
          {q.error && <div className="rounded-lg bg-bad-soft p-2.5 font-mono text-xs text-bad">{q.error}</div>}
          {q.status === "ok" && <DataTable columns={q.columns} rows={q.rows.slice(0, 50)} maxHeight={220} />}
        </Row>
      );
    }
    case "chart": {
      const c = run.charts[step.id];
      return <Row t={step.t} icon={<BarChart3 className="size-3.5" />} tone="accent" title={`Chart ${c?.id}: ${c?.title}`} meta={<span>{c?.type.replace("_", " ")} from {c?.query_id}</span>} />;
    }
    case "check": {
      const c = run.checks[step.id];
      return (
        <Row
          t={step.t}
          icon={c?.passed ? <CircleCheck className="size-3.5" /> : <TriangleAlert className="size-3.5" />}
          tone={c?.passed ? "good" : "warn"}
          title={`Check ${c?.id}: ${c?.description}`}
          meta={<Badge tone={c?.passed ? "good" : "warn"}>{c?.passed ? "passed" : "failed"}</Badge>}
        >
          <div className="font-mono text-xs text-ink-2">{c?.detail}</div>
        </Row>
      );
    }
    case "notice":
      return (
        <Row
          t={step.t}
          icon={step.tone === "bad" ? <CircleX className="size-3.5" /> : step.tone === "warn" ? <TriangleAlert className="size-3.5" /> : <Info className="size-3.5" />}
          tone={step.tone === "info" ? "neutral" : step.tone}
          title={step.text}
        />
      );
    case "report":
      return <Row t={step.t} icon={<FileText className="size-3.5" />} tone="good" title="Report written and verified" meta={<span>number grounding check complete</span>} />;
  }
}

export function Trace({ run }: { run: RunView }) {
  const running = run.status === "running";
  return (
    <div>
      <div className="mb-4 flex items-center gap-2">
        <ListChecks className="size-4 text-ink-3" />
        <h3 className="text-sm font-semibold text-ink">Agent trace</h3>
        {running ? (
          <span className="ml-auto inline-flex items-center gap-1.5 text-xs text-accent">
            <span className="pulse-dot size-1.5 rounded-full bg-accent" /> Working · AI call {run.llmCalls}/{run.budget.llm_calls}
          </span>
        ) : (
          run.status !== "idle" && <span className="ml-auto text-xs text-ink-3">{run.steps.length} steps</span>
        )}
      </div>
      <ol className="relative space-y-4 before:absolute before:bottom-2 before:left-[13px] before:top-2 before:w-px before:bg-line">
        {run.steps.map((s) => (
          <StepRow key={s.key} step={s} run={run} />
        ))}
        {running && (
          <li className="relative pl-10 text-sm text-ink-3">
            <span className="absolute left-0 top-0 flex size-7 items-center justify-center rounded-lg bg-surface-2">
              <Spinner className="text-ink-3" />
            </span>
            Thinking about the next step…
          </li>
        )}
      </ol>
    </div>
  );
}
