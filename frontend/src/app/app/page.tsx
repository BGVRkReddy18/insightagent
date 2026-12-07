"use client";

import { ArrowRight, Calendar, Database, Hash, History, Play, Sparkles, ToggleLeft, Type, Upload } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import { ReportView } from "@/components/report-view";
import { Trace } from "@/components/trace";
import { Badge, Button, Card, Meter, Spinner } from "@/components/ui";
import { api, ApiError, streamRun } from "@/lib/api";
import { cn, fmtSeconds, fmtTokens } from "@/lib/format";
import { applyEvent, emptyRun, replayEvents, type RunView } from "@/lib/run-state";
import type { DemoRunSummary, Profile, ProfileColumn, Sample } from "@/lib/types";

const KIND_ICON: Record<ProfileColumn["kind"], typeof Hash> = { number: Hash, date: Calendar, text: Type, boolean: ToggleLeft };

function ColumnList({ profile }: { profile: Profile }) {
  return (
    <ul className="space-y-0.5">
      {profile.columns.map((c) => {
        const Icon = KIND_ICON[c.kind] ?? Type;
        return (
          <li key={c.name} className="flex items-center gap-2 rounded-md px-1.5 py-1 text-xs hover:bg-surface-2" title={`${c.type} · ${c.distinct.toLocaleString()} distinct`}>
            <Icon className="size-3.5 shrink-0 text-ink-3" />
            <span className="truncate font-mono text-ink">{c.name}</span>
            {c.null_pct > 0 && (
              <Badge tone="warn" className="ml-auto">
                {c.null_pct}% null
              </Badge>
            )}
          </li>
        );
      })}
    </ul>
  );
}

export default function Workspace() {
  const [samples, setSamples] = useState<Sample[]>([]);
  const [demos, setDemos] = useState<DemoRunSummary[]>([]);
  const [datasetId, setDatasetId] = useState<string>("");
  const [profile, setProfile] = useState<Profile | null>(null);
  const [question, setQuestion] = useState("");
  const [run, setRun] = useState<RunView>(emptyRun);
  const [runId, setRunId] = useState<string>("");
  const [isReplay, setIsReplay] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const stopRef = useRef<() => void>(() => {});
  const fileRef = useRef<HTMLInputElement>(null);

  const selectDataset = useCallback(async (id: string) => {
    setDatasetId(id);
    setProfile(null);
    try {
      setProfile(await api.profile(id));
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);

  useEffect(() => {
    (async () => {
      try {
        const [s, d] = await Promise.all([api.samples(), api.demoRuns().catch(() => [])]);
        setSamples(s);
        setDemos(d);
        if (s[0]) {
          await selectDataset(s[0].dataset_id);
          setQuestion(s[0].questions[0] ?? "");
        }
      } catch (e) {
        setError((e as Error).message);
      } finally {
        setLoading(false);
      }
    })();
    return () => stopRef.current();
  }, [selectDataset]);

  const onFile = async (file: File) => {
    setError("");
    setUploading(true);
    try {
      const res = await api.upload(file);
      setDatasetId(res.dataset_id);
      setProfile(res.profile);
      setQuestion("");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setUploading(false);
    }
  };

  const start = async () => {
    if (!datasetId || question.trim().length < 5) return;
    stopRef.current();
    setError("");
    setIsReplay(false);
    setRun({ ...emptyRun, status: "running", question });
    try {
      const { run_id } = await api.startRun(datasetId, question.trim());
      setRunId(run_id);
      stopRef.current = streamRun(run_id, (ev) => setRun((r) => applyEvent(r, ev)), (msg) => setError(msg));
    } catch (e) {
      setRun(emptyRun);
      setError(e instanceof ApiError && e.status === 429 ? `${e.message}` : (e as Error).message);
    }
  };

  const replay = async (id: string) => {
    stopRef.current();
    setError("");
    try {
      const rec = await api.run(id);
      if (!("question" in rec)) return;
      setIsReplay(true);
      setRunId(id);
      setQuestion(rec.question);
      setRun(emptyRun);
      stopRef.current = replayEvents(rec.events, (ev) => setRun((r) => applyEvent(r, ev)));
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const sample = samples.find((s) => s.dataset_id === datasetId);
  const running = run.status === "running";
  const hasRun = run.status !== "idle";

  return (
    <div className="mx-auto grid max-w-7xl gap-6 px-4 py-6 sm:px-6 lg:grid-cols-[280px_minmax(0,1fr)]">
      {/* ------------------------------------------------------------ sidebar */}
      <aside className="space-y-5 lg:sticky lg:top-20 lg:max-h-[calc(100vh-6rem)] lg:self-start lg:overflow-y-auto">
        <section>
          <h2 className="mb-2 text-xs font-semibold uppercase tracking-wider text-ink-3">Dataset</h2>
          <div className="space-y-2">
            {loading && <div className="h-16 animate-pulse rounded-xl bg-surface-2" />}
            {samples.map((s) => (
              <button
                key={s.key}
                onClick={() => {
                  selectDataset(s.dataset_id);
                  setQuestion(s.questions[0] ?? "");
                }}
                className={cn(
                  "w-full rounded-xl border p-3 text-left transition",
                  datasetId === s.dataset_id ? "border-accent bg-accent-soft" : "border-line bg-surface hover:border-line-strong",
                )}
              >
                <div className="flex items-center gap-2 text-sm font-medium text-ink">
                  <Database className="size-3.5 text-ink-3" />
                  {s.title}
                </div>
                <div className="mt-0.5 text-xs text-ink-3">
                  {s.rows.toLocaleString()} rows · {s.columns} columns{s.synthetic && " · synthetic"}
                </div>
              </button>
            ))}
            <button
              onClick={() => fileRef.current?.click()}
              onDragOver={(e) => {
                e.preventDefault();
                setDragOver(true);
              }}
              onDragLeave={() => setDragOver(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragOver(false);
                const f = e.dataTransfer.files?.[0];
                if (f) onFile(f);
              }}
              className={cn(
                "flex w-full flex-col items-center gap-1 rounded-xl border border-dashed p-4 text-center text-xs transition",
                dragOver ? "border-accent bg-accent-soft text-accent" : "border-line-strong text-ink-3 hover:border-accent hover:text-ink",
              )}
            >
              {uploading ? <Spinner /> : <Upload className="size-4" />}
              <span className="font-medium">{uploading ? "Uploading…" : "Upload CSV or Excel"}</span>
              <span>drag & drop · up to 10 MB · public data only</span>
            </button>
            <input
              ref={fileRef}
              type="file"
              accept=".csv,.tsv,.txt,.xlsx,.xls"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) onFile(f);
                e.target.value = "";
              }}
            />
          </div>
        </section>

        {profile && (
          <section>
            <h2 className="mb-2 flex items-center text-xs font-semibold uppercase tracking-wider text-ink-3">
              Columns <span className="ml-auto font-normal normal-case tracking-normal">{profile.row_count.toLocaleString()} rows</span>
            </h2>
            <div className="mb-1 font-mono text-xs text-ink-3">table: {profile.table}</div>
            <ColumnList profile={profile} />
          </section>
        )}

        {hasRun && (
          <section className="space-y-3 rounded-xl border border-line bg-surface p-3">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-ink-3">Budget used</h2>
            <Meter label="AI calls" value={run.llmCalls} max={run.budget.llm_calls || 8} />
            <Meter label="Queries" value={run.queryOrder.length} max={run.budget.queries || 20} />
            <div className="flex justify-between text-xs text-ink-3">
              <span>Tokens</span>
              <span className="tabular-nums text-ink-2">
                {fmtTokens(run.inputTokens)} in · {fmtTokens(run.outputTokens)} out
              </span>
            </div>
            <div className="flex justify-between text-xs text-ink-3">
              <span>Elapsed</span>
              <span className="tabular-nums text-ink-2">{fmtSeconds(run.elapsed)}</span>
            </div>
          </section>
        )}
      </aside>

      {/* ------------------------------------------------------------ main */}
      <div className="min-w-0 space-y-6">
        <Card className="p-4 sm:p-5">
          <label htmlFor="q" className="text-sm font-medium text-ink">
            Ask a question about {sample?.title ?? profile?.name ?? "your data"}
          </label>
          <div className="mt-3 flex flex-col gap-3 sm:flex-row">
            <textarea
              id="q"
              rows={2}
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) start();
              }}
              placeholder="e.g. Why did revenue drop last month? Give me a report."
              className="min-h-[64px] flex-1 resize-none rounded-xl border border-line-strong bg-page px-3.5 py-2.5 text-sm text-ink outline-none transition placeholder:text-ink-3 focus:border-accent focus:ring-4 focus:ring-accent/10"
            />
            <Button onClick={start} disabled={running || !datasetId || question.trim().length < 5} className="h-auto min-h-10 sm:w-36">
              {running && !isReplay ? <Spinner /> : <Sparkles className="size-4" />}
              {running && !isReplay ? "Analysing…" : "Run analysis"}
            </Button>
          </div>
          {sample && (
            <div className="mt-3 flex flex-wrap gap-1.5">
              {sample.questions.map((q) => (
                <button key={q} onClick={() => setQuestion(q)} className="rounded-full border border-line px-2.5 py-1 text-xs text-ink-2 transition hover:border-accent hover:text-accent">
                  {q}
                </button>
              ))}
            </div>
          )}
          <p className="mt-3 text-xs text-ink-3">
            Read-only SQL · fixed chart tools · hard limits on AI calls and queries · ⌘/Ctrl + Enter to run
          </p>
        </Card>

        {error && (
          <div className="rounded-xl border border-bad/30 bg-bad-soft p-4 text-sm text-ink">
            {error}
            {demos.length > 0 && <span className="text-ink-2"> You can still watch a recorded run below.</span>}
          </div>
        )}

        {isReplay && hasRun && (
          <div className="flex items-center gap-2 rounded-xl border border-line bg-surface-2 px-4 py-2.5 text-xs text-ink-2">
            <History className="size-3.5" /> Replaying a recorded run (sped up). No AI calls are being made.
          </div>
        )}

        {!hasRun && (
          <div className="grid gap-4 md:grid-cols-2">
            <Card className="p-5">
              <h3 className="text-sm font-semibold text-ink">What happens when you run</h3>
              <ol className="mt-3 space-y-2 text-sm text-ink-2">
                {["Profiles the data and plans the analysis", "Runs read-only SQL, checks results, fixes its own errors", "Verifies that parts add up to totals", "Writes a report where every number links to its query"].map((t, i) => (
                  <li key={t} className="flex gap-2.5">
                    <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-accent-soft text-[11px] font-semibold text-accent">{i + 1}</span>
                    {t}
                  </li>
                ))}
              </ol>
            </Card>
            <Card className="p-5">
              <h3 className="text-sm font-semibold text-ink">Recorded runs</h3>
              <p className="mt-1 text-xs text-ink-3">Real runs, saved and replayed without using any AI quota.</p>
              <ul className="mt-3 space-y-2">
                {demos.length === 0 && <li className="text-sm text-ink-3">None yet.</li>}
                {demos.map((d) => (
                  <li key={d.id}>
                    <button onClick={() => replay(d.id)} className="group flex w-full items-center gap-3 rounded-lg border border-line p-2.5 text-left transition hover:border-accent">
                      <Play className="size-4 shrink-0 text-accent" />
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm text-ink">{d.question}</span>
                        <span className="block text-xs text-ink-3">
                          {d.dataset_name} · {d.model}
                        </span>
                      </span>
                      <ArrowRight className="size-4 text-ink-3 transition group-hover:translate-x-0.5 group-hover:text-accent" />
                    </button>
                  </li>
                ))}
              </ul>
            </Card>
          </div>
        )}

        {hasRun && (
          <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_400px]">
            <div className="min-w-0">
              {run.report ? (
                <>
                  <ReportView run={run} runId={runId} />
                  {runId && run.status !== "running" && (
                    <Link href={`/runs/${runId}`} className="mt-4 inline-flex items-center gap-1 text-sm text-accent hover:underline">
                      Open shareable report page <ArrowRight className="size-3.5" />
                    </Link>
                  )}
                </>
              ) : run.status === "running" ? (
                <Card className="space-y-4 p-6">
                  <div className="text-sm font-medium text-ink">Analysing: “{run.question}”</div>
                  {[1, 2, 3].map((i) => (
                    <div key={i} className="space-y-2">
                      <div className="h-4 w-2/3 animate-pulse rounded bg-surface-2" />
                      <div className="h-3 w-full animate-pulse rounded bg-surface-2" />
                      <div className="h-3 w-5/6 animate-pulse rounded bg-surface-2" />
                    </div>
                  ))}
                  <p className="text-xs text-ink-3">Runs usually take 30-90 seconds. Watch the trace on the right.</p>
                </Card>
              ) : (
                <Card className="p-6 text-sm text-ink-2">
                  The run ended without a report{run.error ? `: ${run.error}` : "."}
                </Card>
              )}
            </div>
            <div className="xl:sticky xl:top-20 xl:max-h-[calc(100vh-6rem)] xl:self-start xl:overflow-y-auto">
              <Card className="p-5">
                <Trace run={run} />
              </Card>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
