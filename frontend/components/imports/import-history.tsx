"use client";

import { useEffect, useState } from "react";
import {
  abandonImport,
  extractImportImages,
  extractImportText,
  extractImportUrl,
  listImports,
} from "@/lib/api";
import type { JobImport } from "@/types/import";
import { AddJobModal } from "@/components/imports/add-job-modal";
import { ExtractionReviewDrawer } from "@/components/imports/extraction-review-drawer";

function sourceBadgeClass(sourceType: string): string {
  if (sourceType === "image") return "bg-sky-100 text-sky-800";
  if (sourceType === "url") return "bg-violet-100 text-violet-800";
  if (sourceType === "text") return "bg-amber-100 text-amber-900";
  return "bg-zinc-100 text-zinc-700";
}

function statusBadgeClass(status: string): string {
  if (status === "abandoned") return "bg-zinc-200 text-zinc-700";
  if (status === "confirmed") return "bg-emerald-100 text-emerald-800";
  if (status === "reviewed") return "bg-emerald-100 text-emerald-800";
  return "bg-orange-100 text-orange-900";
}

export function ImportHistory() {
  const [imports, setImports] = useState<JobImport[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [reviewTarget, setReviewTarget] = useState<JobImport | null>(null);

  async function refresh() {
    const loaded = await listImports();
    setImports(loaded);
  }

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const loaded = await listImports();
        if (!cancelled) {
          setImports(loaded);
          setError(null);
        }
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load imports");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  async function onAbandon(importId: string) {
    setBusyId(importId);
    setError(null);
    try {
      await abandonImport(importId);
      setMessage("Import archived (abandoned). No JobPosting was created.");
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to abandon import");
    } finally {
      setBusyId(null);
    }
  }

  async function onExtract(item: JobImport) {
    setBusyId(item.id);
    setError(null);
    try {
      let updated: JobImport;
      if (item.source_type === "text") {
        updated = await extractImportText(item.id);
      } else if (item.source_type === "url") {
        updated = await extractImportUrl(item.id);
      } else {
        updated = await extractImportImages(item.id);
      }
      setMessage(`Extraction ${updated.extraction_status} for ${updated.id.slice(0, 8)}.`);
      await refresh();
      if (updated.extraction_status === "extracted") {
        setReviewTarget(updated);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Extraction failed");
      await refresh();
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Imports</h1>
          <p className="mt-2 max-w-2xl text-zinc-600">
            Extract with Gemini, review conflicts/evidence, then save corrections. Canonical jobs arrive in
            Milestone 1F.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setModalOpen(true)}
          className="rounded-md bg-zinc-900 px-4 py-2 text-sm font-medium text-white"
        >
          Add Job
        </button>
      </div>

      {error ? <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p> : null}
      {message ? <p className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-800">{message}</p> : null}

      {imports.length === 0 ? (
        <p className="text-sm text-zinc-500">No imports yet. Use Add Job to create the first record.</p>
      ) : (
        <div className="overflow-x-auto rounded-md border border-zinc-200 bg-white">
          <table className="min-w-full text-left text-sm">
            <thead className="border-b border-zinc-200 bg-zinc-50 text-xs uppercase tracking-wide text-zinc-500">
              <tr>
                <th className="px-4 py-3 font-medium">Created</th>
                <th className="px-4 py-3 font-medium">Source</th>
                <th className="px-4 py-3 font-medium">Extraction</th>
                <th className="px-4 py-3 font-medium">Review</th>
                <th className="px-4 py-3 font-medium">Artifacts</th>
                <th className="px-4 py-3 font-medium">Linked job</th>
                <th className="px-4 py-3 font-medium">Actions</th>
              </tr>
            </thead>
            <tbody>
              {imports.map((item) => (
                <tr key={item.id} className="border-b border-zinc-100 align-top">
                  <td className="px-4 py-3 text-zinc-700">
                    <div>{new Date(item.created_at).toLocaleString()}</div>
                    <div className="font-mono text-[11px] text-zinc-400">{item.id.slice(0, 8)}</div>
                  </td>
                  <td className="px-4 py-3">
                    <span className={`rounded px-1.5 py-0.5 text-xs ${sourceBadgeClass(item.source_type)}`}>
                      {item.source_type}
                    </span>
                    {item.source_url ? (
                      <div className="mt-1 max-w-56 truncate text-xs text-zinc-500" title={item.source_url}>
                        {item.source_url}
                      </div>
                    ) : null}
                    {item.source_text ? (
                      <div className="mt-1 max-w-56 truncate text-xs text-zinc-500" title={item.source_text}>
                        {item.source_text.slice(0, 80)}
                      </div>
                    ) : null}
                  </td>
                  <td className="px-4 py-3 text-zinc-700">
                    <div>{item.extraction_status}</div>
                    {item.extraction_error ? (
                      <div className="mt-1 max-w-48 text-xs text-red-600" title={item.extraction_error}>
                        {item.extraction_error.slice(0, 80)}
                      </div>
                    ) : null}
                  </td>
                  <td className="px-4 py-3">
                    <span className={`rounded px-1.5 py-0.5 text-xs ${statusBadgeClass(item.review_status)}`}>
                      {item.review_status}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-zinc-700">
                    {item.image_count > 0 ? `${item.image_count} image(s)` : "—"}
                  </td>
                  <td className="px-4 py-3 font-mono text-xs text-zinc-500">
                    {item.job_id ? item.job_id.slice(0, 8) : "null"}
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex flex-col items-start gap-2">
                      {item.review_status !== "abandoned" ? (
                        <>
                          <button
                            type="button"
                            onClick={() => void onExtract(item)}
                            disabled={busyId === item.id}
                            className="rounded-md bg-zinc-900 px-2 py-1 text-xs text-white disabled:opacity-50"
                          >
                            Extract with Gemini
                          </button>
                          {item.extraction_result ? (
                            <button
                              type="button"
                              onClick={() => setReviewTarget(item)}
                              className="rounded-md border border-zinc-300 px-2 py-1 text-xs hover:bg-zinc-50"
                            >
                              Open review
                            </button>
                          ) : null}
                          <button
                            type="button"
                            onClick={() => void onAbandon(item.id)}
                            disabled={busyId === item.id}
                            className="rounded-md border border-zinc-300 px-2 py-1 text-xs hover:bg-zinc-50 disabled:opacity-50"
                          >
                            Cancel / archive
                          </button>
                        </>
                      ) : (
                        <span className="text-xs text-zinc-400">Archived</span>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <AddJobModal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        onCreated={() => {
          void refresh();
          setMessage("Import saved locally.");
        }}
      />

      <ExtractionReviewDrawer
        open={Boolean(reviewTarget)}
        jobImport={reviewTarget}
        onClose={() => setReviewTarget(null)}
        onSaved={(updated) => {
          setMessage("Reviewed data saved. Original extraction audit preserved.");
          setImports((current) => current.map((item) => (item.id === updated.id ? updated : item)));
        }}
      />
    </div>
  );
}
