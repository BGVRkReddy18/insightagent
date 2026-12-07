import { ArrowRight, Ban, CircleCheck, FlaskConical, Gauge, Link2, ListChecks, Lock, Search, ShieldCheck, Sparkles, Wrench } from "lucide-react";
import Link from "next/link";

import { SectionTitle } from "@/components/ui";

const FEATURES = [
  { icon: ListChecks, title: "A trace you can follow", text: "Watch every step live: the plan, each SQL query and its result, the decisions in between, and the checks." },
  { icon: Link2, title: "Every number has a source", text: "Findings cite the queries behind them. A grounding check flags any number that doesn't appear in a real query result." },
  { icon: Lock, title: "Read-only by design", text: "SQL is parsed and only SELECT runs, on a read-only connection with file and network access switched off." },
  { icon: Wrench, title: "Fixes its own mistakes", text: "When a query fails, the agent reads the error, repairs the SQL and carries on. Repairs are marked in the trace." },
  { icon: Gauge, title: "Hard budgets", text: "Strict limits on AI calls, queries and time, so a looping agent can't burn credit. It stops cleanly and says why." },
  { icon: FlaskConical, title: "Measured honestly", text: "Tested on synthetic datasets with planted problems and exact answer keys. Scores and failures are published." },
];

function TraceMock() {
  const rows = [
    { icon: Sparkles, tone: "bg-accent-soft text-accent", title: "Plan", meta: "4 steps: trend → regions → drivers → verify" },
    { icon: Search, tone: "bg-good-soft text-good", title: "Q2 · Revenue by region, Mar 2025 vs Mar 2026", meta: "4 rows · 9 ms" },
    { icon: Wrench, tone: "bg-warn-soft text-warn", title: "Q4 · Fixed a typo in a column name", meta: "auto-repaired Q3" },
    { icon: Ban, tone: "bg-bad-soft text-bad", title: "DROP TABLE … blocked by read-only guard", meta: "never reached the database" },
    { icon: CircleCheck, tone: "bg-good-soft text-good", title: "Check V1 · regions add up to the total", meta: "passed" },
  ];
  return (
    <div className="rounded-2xl border border-line bg-surface p-5 shadow-[0_20px_60px_-20px_rgba(79,70,229,0.25)]">
      <div className="mb-4 flex items-center gap-2 text-xs">
        <span className="pulse-dot size-1.5 rounded-full bg-accent" />
        <span className="font-medium text-ink">Agent trace</span>
        <span className="ml-auto text-ink-3">illustrative</span>
      </div>
      <ol className="relative space-y-3.5 before:absolute before:bottom-1 before:left-[13px] before:top-1 before:w-px before:bg-line">
        {rows.map((r) => (
          <li key={r.title} className="relative pl-10">
            <span className={`absolute left-0 top-0 flex size-7 items-center justify-center rounded-lg ${r.tone}`}>
              <r.icon className="size-3.5" />
            </span>
            <div className="text-sm text-ink">{r.title}</div>
            <div className="text-xs text-ink-3">{r.meta}</div>
          </li>
        ))}
      </ol>
      <div className="mt-5 rounded-xl border-l-[3px] border-accent bg-surface-2 p-3 text-sm text-ink">
        North region revenue fell sharply year over year and drove most of the March drop.
        <span className="ml-1.5 inline-flex gap-1 align-middle">
          {["Q2", "Q13"].map((q) => (
            <span key={q} className="rounded border border-line bg-surface px-1 font-mono text-[10px] text-accent">
              {q}
            </span>
          ))}
        </span>
      </div>
    </div>
  );
}

export default function Home() {
  return (
    <div>
      {/* hero */}
      <section className="relative overflow-hidden">
        <div className="hero-grid absolute inset-0" aria-hidden />
        <div className="relative mx-auto grid max-w-7xl items-center gap-12 px-4 pb-20 pt-16 sm:px-6 lg:grid-cols-[1.1fr_1fr] lg:pt-24">
          <div>
            <div className="inline-flex items-center gap-2 rounded-full border border-line bg-surface px-3 py-1 text-xs text-ink-2">
              <ShieldCheck className="size-3.5 text-good" /> Read-only · evidence-linked · honestly evaluated
            </div>
            <h1 className="mt-6 text-4xl font-semibold tracking-tight text-ink sm:text-5xl lg:text-6xl">
              Your AI data analyst.
              <br />
              <span className="text-accent">Every number backed by evidence.</span>
            </h1>
            <p className="mt-6 max-w-xl text-lg leading-relaxed text-ink-2">
              Upload a spreadsheet and ask a question in plain English. InsightAgent profiles the data, runs read-only SQL,
              checks its own numbers and writes a report you can verify, down to the query behind each figure.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link href="/app" className="inline-flex h-11 items-center gap-2 rounded-xl bg-accent px-5 text-sm font-medium text-accent-ink shadow-sm transition hover:brightness-110">
                Try it on sample data <ArrowRight className="size-4" />
              </Link>
              <Link href="/about" className="inline-flex h-11 items-center gap-2 rounded-xl border border-line-strong bg-surface px-5 text-sm font-medium text-ink transition hover:bg-surface-2">
                How it works
              </Link>
            </div>
          </div>
          <TraceMock />
        </div>
      </section>

      {/* how it works */}
      <section className="border-y border-line bg-surface">
        <div className="mx-auto max-w-7xl px-4 py-20 sm:px-6">
          <SectionTitle eyebrow="How it works" title="Works like a careful junior analyst">
            The AI only decides what to look at next. A fixed set of safe tools does the actual work, and every result is recorded.
          </SectionTitle>
          <div className="mt-12 grid gap-6 md:grid-cols-3">
            {[
              { n: "1", t: "Profile & plan", d: "Columns, types, missing values and ranges, then a short plan for the question." },
              { n: "2", t: "Query, check, repeat", d: "Read-only SQL in batches. It reads results, fixes failed queries and verifies totals." },
              { n: "3", t: "Report with receipts", d: "Summary, findings, charts and recommendations, with each finding linked to its queries. Also as a PDF." },
            ].map((s) => (
              <div key={s.n} className="rounded-2xl border border-line bg-page p-6">
                <div className="flex size-8 items-center justify-center rounded-lg bg-accent text-sm font-semibold text-accent-ink">{s.n}</div>
                <h3 className="mt-4 font-semibold text-ink">{s.t}</h3>
                <p className="mt-2 text-sm leading-relaxed text-ink-2">{s.d}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* features */}
      <section className="mx-auto max-w-7xl px-4 py-20 sm:px-6">
        <SectionTitle eyebrow="Why trust it" title="Built so you can check it, not just believe it" />
        <div className="mt-12 grid gap-px overflow-hidden rounded-2xl border border-line bg-line sm:grid-cols-2 lg:grid-cols-3">
          {FEATURES.map((f) => (
            <div key={f.title} className="bg-surface p-6">
              <f.icon className="size-5 text-accent" />
              <h3 className="mt-4 font-semibold text-ink">{f.title}</h3>
              <p className="mt-2 text-sm leading-relaxed text-ink-2">{f.text}</p>
            </div>
          ))}
        </div>
      </section>

      {/* stack + cta */}
      <section className="border-t border-line bg-surface">
        <div className="mx-auto flex max-w-7xl flex-col items-start gap-8 px-4 py-16 sm:px-6 lg:flex-row lg:items-center">
          <div className="flex-1">
            <h2 className="text-2xl font-semibold tracking-tight text-ink">See where it succeeds and where it fails</h2>
            <p className="mt-2 max-w-2xl text-ink-2">
              The evaluation page reports how many planted problems the agent finds, whether its numbers match the answer key exactly, and what went wrong.
            </p>
            <div className="mt-5 flex flex-wrap gap-2 text-xs text-ink-3">
              {["Python", "FastAPI", "DuckDB", "sqlglot", "Gemini / Claude", "Next.js", "Tailwind", "ECharts", "ReportLab", "pytest"].map((t) => (
                <span key={t} className="rounded-md border border-line px-2 py-1">
                  {t}
                </span>
              ))}
            </div>
          </div>
          <Link href="/eval" className="inline-flex h-11 items-center gap-2 rounded-xl border border-line-strong bg-page px-5 text-sm font-medium text-ink transition hover:bg-surface-2">
            View evaluation <ArrowRight className="size-4" />
          </Link>
        </div>
      </section>
    </div>
  );
}
