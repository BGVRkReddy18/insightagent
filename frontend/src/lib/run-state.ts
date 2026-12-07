import type { AgentEvent, ChartSpec, CheckRecord, Grounding, QueryRecord, Report, RunRecord, RunStats } from "./types";

export type Step =
  | { kind: "plan" | "thought"; key: string; t: number; text: string }
  | { kind: "query"; key: string; t: number; id: string }
  | { kind: "chart"; key: string; t: number; id: string }
  | { kind: "check"; key: string; t: number; id: string }
  | { kind: "notice"; key: string; t: number; tone: "warn" | "bad" | "info"; text: string }
  | { kind: "report"; key: string; t: number };

export interface RunView {
  status: "idle" | "running" | "completed" | "partial" | "failed";
  question: string;
  dataset: string;
  table: string;
  provider: string;
  model: string;
  budget: { llm_calls: number; queries: number; seconds: number };
  llmCalls: number;
  inputTokens: number;
  outputTokens: number;
  elapsed: number;
  rowCount?: number;
  columnCount?: number;
  queries: Record<string, QueryRecord>;
  queryOrder: string[];
  charts: Record<string, ChartSpec>;
  checks: Record<string, CheckRecord>;
  steps: Step[];
  report: Report | null;
  grounding: Grounding | null;
  stats: RunStats | null;
  error: string;
  stopReason: string;
}

export const emptyRun: RunView = {
  status: "idle",
  question: "",
  dataset: "",
  table: "",
  provider: "",
  model: "",
  budget: { llm_calls: 0, queries: 0, seconds: 0 },
  llmCalls: 0,
  inputTokens: 0,
  outputTokens: 0,
  elapsed: 0,
  queries: {},
  queryOrder: [],
  charts: {},
  checks: {},
  steps: [],
  report: null,
  grounding: null,
  stats: null,
  error: "",
  stopReason: "",
};

const s = (v: unknown) => (typeof v === "string" ? v : "");

export function applyEvent(prev: RunView, ev: AgentEvent): RunView {
  const r: RunView = { ...prev, elapsed: Math.max(prev.elapsed, ev.t ?? 0) };
  const key = `${ev.type}-${ev.seq}`;
  switch (ev.type) {
    case "run_started":
      return {
        ...emptyRun,
        status: "running",
        question: s(ev.question),
        dataset: s(ev.dataset),
        table: s(ev.table),
        provider: s(ev.provider),
        model: s(ev.model),
        budget: (ev.budget as RunView["budget"]) ?? emptyRun.budget,
      };
    case "profile":
      r.rowCount = ev.row_count as number;
      r.columnCount = ev.column_count as number;
      return r;
    case "llm_call":
      r.llmCalls = ev.n as number;
      r.inputTokens += (ev.input_tokens as number) || 0;
      r.outputTokens += (ev.output_tokens as number) || 0;
      return r;
    case "model_fallback":
      r.model = s(ev.to);
      r.steps = [...r.steps, { kind: "notice", key, t: ev.t, tone: "info", text: `${s(ev.reason)} (${s(ev.from)} → ${s(ev.to)})` }];
      return r;
    case "plan":
    case "thought":
      r.steps = [...r.steps, { kind: ev.type, key, t: ev.t, text: s(ev.text) }];
      return r;
    case "query": {
      const id = s(ev.id);
      r.queries = { ...r.queries, [id]: { id, sql: s(ev.sql), purpose: s(ev.purpose), status: "running", columns: [], rows: [] } };
      r.queryOrder = [...r.queryOrder, id];
      r.steps = [...r.steps, { kind: "query", key, t: ev.t, id }];
      return r;
    }
    case "query_result": {
      const id = s(ev.id);
      const q = r.queries[id];
      if (!q) return r;
      r.queries = {
        ...r.queries,
        [id]: {
          ...q,
          status: "ok",
          columns: (ev.columns as string[]) ?? [],
          rows: (ev.rows as QueryRecord["rows"]) ?? [],
          row_count: ev.row_count as number,
          truncated: Boolean(ev.truncated),
          elapsed_ms: ev.elapsed_ms as number,
          repair_of: (ev.repair_of as string | null) ?? null,
        },
      };
      return r;
    }
    case "query_error": {
      const id = s(ev.id);
      const q = r.queries[id];
      if (!q) return r;
      r.queries = { ...r.queries, [id]: { ...q, status: ev.kind === "blocked" ? "blocked" : "error", error: s(ev.error) } };
      return r;
    }
    case "chart": {
      const { chart_type, ...rest } = ev as unknown as Omit<ChartSpec, "type"> & { chart_type: ChartSpec["type"] };
      const c: ChartSpec = { ...rest, type: chart_type };
      r.charts = { ...r.charts, [c.id]: c };
      r.steps = [...r.steps, { kind: "chart", key, t: ev.t, id: c.id }];
      return r;
    }
    case "check": {
      const c = ev as unknown as CheckRecord;
      r.checks = { ...r.checks, [c.id]: c };
      r.steps = [...r.steps, { kind: "check", key, t: ev.t, id: c.id }];
      return r;
    }
    case "budget_warning":
      r.steps = [...r.steps, { kind: "notice", key, t: ev.t, tone: "warn", text: s(ev.message) }];
      return r;
    case "budget_stop":
      r.steps = [...r.steps, { kind: "notice", key, t: ev.t, tone: "warn", text: s(ev.reason) }];
      return r;
    case "error":
      r.error = s(ev.message);
      r.steps = [...r.steps, { kind: "notice", key, t: ev.t, tone: "bad", text: s(ev.message) }];
      return r;
    case "report":
      r.report = ev.report as Report;
      r.grounding = ev.grounding as Grounding;
      r.steps = [...r.steps, { kind: "report", key, t: ev.t }];
      return r;
    case "done":
      r.status = (s(ev.status) as RunView["status"]) || "failed";
      r.stats = (ev.stats as RunStats) ?? null;
      r.stopReason = s(ev.stop_reason);
      if (ev.error) r.error = s(ev.error);
      return r;
    default:
      return r;
  }
}

export function viewFromEvents(events: AgentEvent[]): RunView {
  return events.reduce(applyEvent, emptyRun);
}

/** Which query ids does the report cite (for highlighting evidence)? */
export function citedIds(report: Report | null): Set<string> {
  const out = new Set<string>();
  report?.findings.forEach((f) => f.evidence.forEach((e) => out.add(e)));
  report?.recommendations.forEach((rec) => rec.evidence.forEach((e) => out.add(e)));
  return out;
}

/** Build the view from a saved run record; the ledger has the full query results (events carry a preview). */
export function viewFromRecord(rec: RunRecord): RunView {
  const v = viewFromEvents(rec.events ?? []);
  const queries = { ...v.queries };
  for (const q of rec.ledger?.queries ?? []) {
    queries[q.id] = { ...queries[q.id], ...q, row_count: queries[q.id]?.row_count ?? q.rows.length };
  }
  const charts = { ...v.charts };
  for (const c of rec.ledger?.charts ?? []) charts[c.id] = c;
  return { ...v, queries, charts, report: rec.report ?? v.report, grounding: rec.grounding ?? v.grounding, stats: rec.stats ?? v.stats };
}

/** Replay recorded events with (compressed) timing. Returns a cancel function. */
export function replayEvents(events: AgentEvent[], onEvent: (ev: AgentEvent) => void, speed = 6): () => void {
  let cancelled = false;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let i = 0;
  const next = () => {
    if (cancelled || i >= events.length) return;
    const ev = events[i++];
    onEvent(ev);
    const gap = i < events.length ? Math.min(1400, Math.max(120, ((events[i].t - ev.t) * 1000) / speed)) : 0;
    timer = setTimeout(next, gap);
  };
  next();
  return () => {
    cancelled = true;
    if (timer) clearTimeout(timer);
  };
}
