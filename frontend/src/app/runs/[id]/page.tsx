import { Suspense } from "react";

import { RunPage } from "@/components/run-page";

export default function Page() {
  return (
    <Suspense fallback={<div className="mx-auto mt-14 h-64 max-w-7xl animate-pulse rounded-2xl bg-surface-2" />}>
      <RunPage />
    </Suspense>
  );
}
