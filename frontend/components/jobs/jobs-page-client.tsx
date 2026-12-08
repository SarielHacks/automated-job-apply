"use client";

import { Suspense } from "react";
import { JobsWorkspace } from "@/components/jobs/jobs-workspace";

export function JobsPageClient() {
  return (
    <Suspense fallback={<p className="text-sm text-zinc-500">Loading jobs…</p>}>
      <JobsWorkspace />
    </Suspense>
  );
}
