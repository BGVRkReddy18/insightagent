import type { Metadata } from "next";

import { SectionTitle } from "@/components/ui";

export const metadata: Metadata = { title: "How it works" };

function Box({ title, items, accent = false }: { title: string; items: string[]; accent?: boolean }) {
  return (
    <div className={`rounded-xl border p-4 ${accent ? "border-accent bg-accent-soft" : "border-line bg-surface"}`}>
      <div className="text-sm font-semibold text-ink">{title}</div>
      <ul className="mt-2 space-y-1 text-xs text-ink-2">
        {items.map((i) => (
          <li key={i}>{i}</li>
        ))}
      </ul>
    </div>
  );
}

function Arrow({ label }: { label: string }) {
  return (
    <div className="flex flex-col items-center py-1 text-[11px] text-ink-3" aria-hidden>
      <div className="h-5 w-px bg-line-strong" />
      {label}
      <div className="h-5 w-px bg-line-strong" />
    </div>
  );
}

export default function About() {
  return (
    <div className="mx-auto max-w-5xl px-4 py-12 sm:px-6">
      <SectionTitle eyebrow="How it works" title="Architecture, guardrails and limits">
        The language model never touches the data directly. It chooses tools; the tools run checked, read-only operations and record everything.
      </SectionTitle>

      <div className="mt-10 rounded-2xl border border-line bg-surface-2 p-6">
        <Box title="Website (Next.js on Vercel)" items={["Upload or pick a dataset, ask a question", "Live trace over Server-Sent Events", "Report with evidence drawer · PDF download"]} />
        <Arrow label="question + file  ·  live events back" />
        <div className="rounded-xl border border-line bg-surface p-4">
          <div className="text-sm font-semibold text-ink">API (FastAPI on Render, Docker)</div>
          <div className="mt-3 grid gap-3 md:grid-cols-3">
            <Box accent title="Agent loop" items={["profile → plan → query → check", "self-repair on failed SQL", "budgets: AI calls, queries, time", "grounding check on the report"]} />
            <Box title="Tools (fixed set)" items={["run_sql: read-only DuckDB", "make_chart: from a query result", "check_sum: parts vs total", "final_report: structured"]} />
            <Box title="LLM switch" items={["LLM_PROVIDER=gemini (free tier)", "LLM_PROVIDER=claude (paid)", "timeouts, retries, backup models", "disk cache for evaluation"]} />
          </div>
        </div>
      </div>

      <div className="mt-12 grid gap-6 md:grid-cols-2">
        <section className="rounded-2xl border border-line bg-surface p-6">
          <h3 className="font-semibold text-ink">Three layers of read-only safety</h3>
          <ol className="mt-3 list-decimal space-y-2 pl-5 text-sm text-ink-2">
            <li>Every query is parsed (sqlglot). Only a single SELECT over the dataset table is allowed; writes, settings, file readers and table functions are rejected with a clear message.</li>
            <li>The database file is opened read-only with external file/network access disabled and the configuration locked.</li>
            <li>Each query has a time limit and a row limit.</li>
          </ol>
        </section>
        <section className="rounded-2xl border border-line bg-surface p-6">
          <h3 className="font-semibold text-ink">What “every number is grounded” means</h3>
          <p className="mt-3 text-sm text-ink-2">
            After the report is written, code extracts every number from it and looks for it, at the precision written, in the results of the queries that ran. Numbers that are not found are shown with a warning.
          </p>
          <p className="mt-2 text-sm text-ink-2">
            <b className="text-ink">What it does not prove:</b> that the query itself was the right one. A query with a logic mistake still produces &ldquo;grounded&rdquo; numbers. That is why each finding links to its SQL.
          </p>
        </section>
        <section className="rounded-2xl border border-line bg-surface p-6 md:col-span-2">
          <h3 className="font-semibold text-ink">Known limitations</h3>
          <ul className="mt-3 grid gap-2 text-sm text-ink-2 md:grid-cols-2">
            <li>• Free AI tiers are rate-limited (about 20 requests per model per day), so the public demo mostly shows recorded runs.</li>
            <li>• Smaller free models can miss root causes (e.g. finding <i>where</i> revenue fell but not <i>why</i>).</li>
            <li>• One table per analysis; no joins across files yet.</li>
            <li>• Free hosting sleeps when idle: the first request can take 30-60 seconds.</li>
            <li>• On free AI tiers the provider may use prompts to improve its products: use public or synthetic data only.</li>
            <li>• Uploads are limited to 10 MB and are deleted after a few hours.</li>
          </ul>
        </section>
      </div>
    </div>
  );
}
