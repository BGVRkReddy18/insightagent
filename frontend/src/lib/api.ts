import type { AgentEvent, DemoRunSummary, Profile, RunRecord, Sample } from "./types";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(message: string, public status: number) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, { ...init, cache: "no-store" });
  } catch {
    throw new ApiError(
      "Can't reach the InsightAgent server. If it's the free hosting, it may be waking up (about 30-60 s): try again shortly.",
      0,
    );
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* not JSON */
    }
    throw new ApiError(detail || `Request failed (${res.status})`, res.status);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => request<{ status: string; provider: string; model: string; live_runs_enabled: boolean; limits: Record<string, number> }>("/api/health"),
  samples: () => request<Sample[]>("/api/samples"),
  profile: (datasetId: string) => request<Profile>(`/api/datasets/${datasetId}/profile`),
  upload: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<{ dataset_id: string; name: string; table: string; rows: number; profile: Profile }>(
      "/api/datasets",
      { method: "POST", body: fd },
    );
  },
  startRun: (datasetId: string, question: string) =>
    request<{ run_id: string }>("/api/runs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ dataset_id: datasetId, question }),
    }),
  run: (id: string) => request<RunRecord | { id: string; status: "running"; events: AgentEvent[] }>(`/api/runs/${id}`),
  demoRuns: () => request<DemoRunSummary[]>("/api/demo/runs"),
  evalResults: () => request<Record<string, unknown> & { available: boolean }>("/api/eval"),
  pdfUrl: (id: string) => `${API_URL}/api/runs/${id}/report.pdf`,
};

/** Follow a live run. Returns a function that stops listening. */
export function streamRun(
  runId: string,
  onEvent: (ev: AgentEvent) => void,
  onError: (message: string) => void,
): () => void {
  const es = new EventSource(`${API_URL}/api/runs/${runId}/events`);
  let finished = false;
  es.addEventListener("agent", (msg) => {
    const ev = JSON.parse((msg as MessageEvent).data) as AgentEvent;
    onEvent(ev);
    if (ev.type === "done") {
      finished = true;
      es.close();
    }
  });
  es.onerror = () => {
    if (!finished) {
      // EventSource retries on its own; if the server closed the stream after the end, stop.
      if (es.readyState === EventSource.CLOSED) onError("Lost connection to the live run.");
    }
  };
  return () => es.close();
}
