import { Suspense } from "react";
import { ResumesPageClient } from "@/components/resumes/resumes-page-client";

export default function ResumesPage() {
  return (
    <section className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Resumes</h1>
        <p className="mt-2 max-w-2xl text-zinc-600">
          Upload original PDF/DOCX resumes per candidate profile, parse them into structured JSON, and correct
          uncertain fields without changing the stored original file.
        </p>
      </div>
      <Suspense fallback={<p className="text-sm text-zinc-500">Loading resume workspace…</p>}>
        <ResumesPageClient />
      </Suspense>
    </section>
  );
}
