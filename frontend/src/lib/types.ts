// Shapes returned by the InsightAgent API (mirrors backend/src/insightagent).

export type Cell = string | number | boolean | null;

export interface AgentEvent {
  seq: number;
  t: number;
  type: string;
  [key: string]: unknown;
}

export interface QueryRecord {
  id: string;
  sql: string;
  purpose: string;
  status: "ok" | "error" | "blocked" | "running";
  columns: string[];
  rows: Cell[][];
  truncated?: boolean;
  elapsed_ms?: number;
  error?: string;
  repair_of?: string | null;
  row_count?: number;
}

export interface ChartSpec {
  id: string;
  type: "line" | "bar" | "horizontal_bar" | "stacked_bar" | "pie" | "scatter";
  title: string;
  query_id: string;
  x: string;
  y: string[];
  series?: string | null;
  x_label?: string;
  y_label?: string;
  data: Record<string, Cell>[];
}

export interface CheckRecord {
  id: string;
  description: string;
  passed: boolean;
  detail: string;
}

export interface Finding {
  headline: string;
  detail: string;
  kind: "insight" | "data_quality" | "normal_pattern";
  evidence: string[];
  invalid_evidence?: string[];
  chart_ids: string[];
  ungrounded_numbers: string[];
}

export interface Report {
  title: string;
  summary: string;
  findings: Finding[];
  recommendations: { text: string; evidence: string[] }[];
  data_quality_notes: string[];
  limitations: string[];
  partial: boolean;
}

export interface Grounding {
  checked: number;
  grounded: number;
  rate: number;
  ungrounded: { text: string }[];
}

export interface RunStats {
  llm_calls: number;
  cached_llm_calls: number;
  input_tokens: number;
  output_tokens: number;
  queries: number;
  failed_queries: number;
  blocked_queries: number;
  repaired_queries: number;
  charts: number;
  checks: number;
  checks_failed: number;
  seconds: number;
}

export interface RunRecord {
  id: string;
  dataset_id: string;
  dataset_name: string;
  table: string;
  question: string;
  provider: string;
  model: string;
  status: "running" | "completed" | "partial" | "failed";
  stop_reason: string;
  created_at: string;
  events: AgentEvent[];
  report: Report | null;
  grounding: Grounding;
  stats: RunStats;
  error: string;
  ledger?: { queries: QueryRecord[]; charts: ChartSpec[]; checks: CheckRecord[] };
}

export interface ProfileColumn {
  name: string;
  type: string;
  kind: "number" | "date" | "text" | "boolean";
  nulls: number;
  null_pct: number;
  distinct: number;
  min?: Cell;
  max?: Cell;
  mean?: number | null;
  sum?: number | null;
  top_values?: { value: Cell; count: number }[];
}

export interface Profile {
  dataset_id: string;
  name: string;
  table: string;
  row_count: number;
  column_count: number;
  columns: ProfileColumn[];
  sample: { columns: string[]; rows: Cell[][] };
}

export interface Sample {
  key: string;
  title: string;
  description: string;
  questions: string[];
  synthetic: boolean;
  dataset_id: string;
  rows: number;
  columns: number;
  table: string;
}

export interface DemoRunSummary {
  id: string;
  question: string;
  dataset_name: string;
  status: string;
  model: string;
  stats: Partial<RunStats>;
  grounding: Partial<Grounding>;
}
