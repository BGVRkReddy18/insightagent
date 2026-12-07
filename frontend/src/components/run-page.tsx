"use client";

import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { ReportView } from "@/components/report-view";
import { Trace } from "@/components/trace";
import { Card } from "@/components/ui";
import { api } from "@/lib/api";
import { viewFromRecord, type RunView } from "@/lib/run-state";

export function RunPage() {
  const { id } = useParams<{ id: string }>();
  const [run, setRun] = useState<RunView | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api
      .run(id)
      .then((rec) => {
        if ("question" in rec) setRun(viewFromRecord(rec));
        else setError("This run is still in progress. Open it from the workspace to follow it live.");
      })
      .catch((e) => setError((e as Error).message));
  }, [id]);

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
      <Link href="/app" className="inline-flex items-center gap-1 text-sm text-ink-3 hover:text-ink">
        <ArrowLeft className="size-3.5" /> Workspace
      </Link>
      {error && <div className="mt-6 rounded-xl border border-bad/30 bg-bad-soft p-4 text-sm text-ink">{error}</div>}
      {!run && !error && <div className="mt-6 h-64 animate-pulse rounded-2xl bg-surface-2" />}
      {run && (
        <>
          <p className="mt-4 text-sm text-ink-3">
            Question: <span className="text-ink">“{run.question}”</span>
          </p>
          <div className="mt-6 grid gap-6 xl:grid-cols-[minmax(0,1fr)_400px]">
            <div className="min-w-0">
              {run.report ? <ReportView run={run} runId={id} /> : <Card className="p-6 text-sm text-ink-2">This run has no report ({run.status}).</Card>}
            </div>
            <div className="xl:sticky xl:top-20 xl:max-h-[calc(100vh-6rem)] xl:self-start xl:overflow-y-auto">
              <Card className="p-5">
                <Trace run={run} />
              </Card>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
