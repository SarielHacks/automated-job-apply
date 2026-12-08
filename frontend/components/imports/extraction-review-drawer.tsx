"use client";

import { useEffect, useMemo, useState } from "react";
import {
  confirmImport,
  type ConfirmImportResult,
  listProfiles,
  reviewImport,
} from "@/lib/api";
import type { JobExtraction, JobImport, JobImportReviewUpdate } from "@/types/import";
import type { Profile } from "@/types/resume";

type Props = {
  open: boolean;
  jobImport: JobImport | null;
  onClose: () => void;
  onSaved: (updated: JobImport) => void;
  onConfirmed?: (result: ConfirmImportResult) => void;
};

function asExtraction(value: JobImport["extraction_result"]): JobExtraction | null {
  if (!value || typeof value !== "object") return null;
  return value as JobExtraction;
}

function listToCsv(values: string[] | undefined): string {
  return (values || []).join(", ");
}

function csvToList(value: string): string[] {
  return value
    .split(",")
    .map((part) => part.trim())
    .filter(Boolean);
}

export function ExtractionReviewDrawer({ open, jobImport, onClose, onSaved, onConfirmed }: Props) {
  const extraction = useMemo(() => asExtraction(jobImport?.extraction_result ?? null), [jobImport]);
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [draft, setDraft] = useState<JobImportReviewUpdate | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [evidenceOpen, setEvidenceOpen] = useState(true);
  const [duplicate, setDuplicate] = useState<ConfirmImportResult | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    (async () => {
      try {
        const loaded = await listProfiles();
        if (!cancelled) setProfiles(loaded);
      } catch {
        if (!cancelled) setProfiles([]);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [open]);

  useEffect(() => {
    if (!open || !jobImport || !extraction) {
      setDraft(null);
      return;
    }
    const recommendation = jobImport.profile_recommendation as
      | { recommended_profile_id?: string | null }
      | null;
    const corrections = jobImport.user_corrections as Partial<JobImportReviewUpdate> | null;
    setDraft({
      job_title: corrections?.job_title ?? extraction.job_title,
      company_name: corrections?.company_name ?? extraction.company_name,
      location: corrections?.location ?? extraction.location,
      experience_required: corrections?.experience_required ?? extraction.experience_required,
      required_skills: corrections?.required_skills ?? extraction.required_skills ?? [],
      preferred_skills: corrections?.preferred_skills ?? extraction.preferred_skills ?? [],
      education: corrections?.education ?? extraction.education,
      salary_range: corrections?.salary_range ?? extraction.salary_range,
      employment_type: corrections?.employment_type ?? extraction.employment_type,
      job_description: corrections?.job_description ?? extraction.job_description,
      recruiter_email: corrections?.recruiter_email ?? extraction.recruiter_email,
      application_url: corrections?.application_url ?? extraction.application_url,
      posting_date: corrections?.posting_date ?? extraction.posting_date,
      selected_profile_id:
        corrections?.selected_profile_id ?? recommendation?.recommended_profile_id ?? null,
    });
    setError(null);
    setDuplicate(null);
    setMessage(null);
  }, [open, jobImport, extraction]);

  if (!open || !jobImport || !extraction || !draft) return null;

  const reviewFields = new Set(extraction.fields_requiring_review || []);
  const confidencePct = Math.round((extraction.extraction_confidence ?? 0) * 100);
  const recommendation = jobImport.profile_recommendation as
    | {
        recommended_profile_id?: string | null;
        match_score?: number;
        match_reason?: string;
        validation_rejected?: boolean;
      }
    | null;

  function fieldClass(name: string): string {
    return reviewFields.has(name)
      ? "rounded-md border border-amber-300 bg-amber-50 px-3 py-2"
      : "rounded-md border border-zinc-300 bg-white px-3 py-2";
  }

  async function onSave() {
    if (!jobImport || !draft) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await reviewImport(jobImport.id, draft);
      onSaved(updated);
      setMessage("Reviewed data saved.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save review");
    } finally {
      setBusy(false);
    }
  }

  async function runConfirm(options: {
    force_create_new?: boolean;
    use_existing_job_id?: string;
  } = {}) {
    if (!jobImport || !draft) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      // Persist latest edits before confirm.
      await reviewImport(jobImport.id, draft);
      const result = await confirmImport(jobImport.id, {
        profile_id: draft.selected_profile_id,
        force_create_new: options.force_create_new ?? false,
        use_existing_job_id: options.use_existing_job_id,
      });
      if (!result.confirmed && result.duplicate_detected) {
        setDuplicate(result);
        return;
      }
      setDuplicate(null);
      setMessage(`Confirmed job ${result.job?.job_title ?? ""} at ${result.job?.company_name ?? ""}.`);
      onConfirmed?.(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Confirm failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-zinc-950/40">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="extraction-review-title"
        className="flex h-full w-full max-w-xl flex-col bg-white shadow-xl"
      >
        <div className="flex items-start justify-between gap-3 border-b border-zinc-200 px-5 py-4">
          <div>
            <h2 id="extraction-review-title" className="text-lg font-semibold tracking-tight">
              Extraction review
            </h2>
            <p className="mt-1 text-sm text-zinc-600">
              Confidence{" "}
              <span className="rounded bg-zinc-100 px-1.5 py-0.5 text-xs font-medium">
                {confidencePct}%
              </span>
              {" · "}
              original extraction stays immutable; edits save as review corrections.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-md px-2 py-1 text-sm text-zinc-500 hover:bg-zinc-100"
            disabled={busy}
          >
            Close
          </button>
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto px-5 py-4">
          {error ? <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p> : null}
          {message ? <p className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-800">{message}</p> : null}

          {duplicate?.duplicate_detected ? (
            <div className="space-y-3 rounded-md border border-amber-300 bg-amber-50 px-3 py-3">
              <h3 className="text-sm font-semibold text-amber-950">Duplicate job detected</h3>
              <p className="text-sm text-amber-900">
                {duplicate.match_detail || "An existing canonical JobPosting looks like the same role."}
              </p>
              <p className="text-xs text-amber-900">
                Existing: {duplicate.existing_job?.job_title} @ {duplicate.existing_job?.company_name}
                {duplicate.existing_evaluation
                  ? ` · evaluation ${duplicate.existing_evaluation.match_score}`
                  : ""}
                {duplicate.existing_application
                  ? ` · application ${duplicate.existing_application.application_status}`
                  : ""}
              </p>
              <div className="flex flex-wrap gap-2">
                <a
                  href={`/jobs?jobId=${duplicate.existing_job?.id ?? ""}`}
                  className="rounded-md border border-amber-400 bg-white px-2 py-1 text-xs"
                >
                  View Existing Record
                </a>
                <button
                  type="button"
                  className="rounded-md bg-zinc-900 px-2 py-1 text-xs text-white"
                  disabled={busy || !duplicate.existing_job?.id}
                  onClick={() =>
                    void runConfirm({ use_existing_job_id: duplicate.existing_job?.id })
                  }
                >
                  Use Existing Job
                </button>
                <button
                  type="button"
                  className="rounded-md border border-amber-500 px-2 py-1 text-xs"
                  disabled={busy}
                  onClick={() => void runConfirm({ force_create_new: true })}
                >
                  Import Anyway
                </button>
              </div>
            </div>
          ) : null}

          {(extraction.conflicts_detected || []).length ? (
            <div className="rounded-md border border-amber-300 bg-amber-50 px-3 py-3">
              <h3 className="text-sm font-semibold text-amber-900">Conflicts across slides</h3>
              <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-amber-900">
                {extraction.conflicts_detected.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </div>
          ) : null}

          {(extraction.fields_requiring_review || []).length ? (
            <div className="flex flex-wrap gap-2">
              {extraction.fields_requiring_review.map((field) => (
                <span key={field} className="rounded bg-amber-100 px-2 py-0.5 text-xs text-amber-900">
                  Review: {field}
                </span>
              ))}
            </div>
          ) : null}

          <div className="grid gap-3">
            {(
              [
                ["job_title", "Job title"],
                ["company_name", "Company"],
                ["location", "Location"],
                ["experience_required", "Experience required"],
                ["employment_type", "Employment type"],
                ["salary_range", "Salary range"],
                ["education", "Education"],
                ["recruiter_email", "Recruiter email"],
                ["application_url", "Application URL"],
                ["posting_date", "Posting date"],
              ] as const
            ).map(([key, label]) => (
              <label key={key} className="flex flex-col gap-1 text-sm">
                <span className="font-medium text-zinc-800">{label}</span>
                <input
                  className={fieldClass(key)}
                  value={draft[key] ?? ""}
                  onChange={(event) =>
                    setDraft((current) =>
                      current ? { ...current, [key]: event.target.value || null } : current,
                    )
                  }
                />
              </label>
            ))}

            <label className="flex flex-col gap-1 text-sm">
              <span className="font-medium text-zinc-800">Required skills (comma-separated)</span>
              <input
                className={fieldClass("required_skills")}
                value={listToCsv(draft.required_skills)}
                onChange={(event) =>
                  setDraft((current) =>
                    current ? { ...current, required_skills: csvToList(event.target.value) } : current,
                  )
                }
              />
            </label>

            <label className="flex flex-col gap-1 text-sm">
              <span className="font-medium text-zinc-800">Preferred skills (comma-separated)</span>
              <input
                className={fieldClass("preferred_skills")}
                value={listToCsv(draft.preferred_skills)}
                onChange={(event) =>
                  setDraft((current) =>
                    current ? { ...current, preferred_skills: csvToList(event.target.value) } : current,
                  )
                }
              />
            </label>

            <label className="flex flex-col gap-1 text-sm">
              <span className="font-medium text-zinc-800">Job description</span>
              <textarea
                rows={6}
                className={fieldClass("job_description")}
                value={draft.job_description ?? ""}
                onChange={(event) =>
                  setDraft((current) =>
                    current
                      ? { ...current, job_description: event.target.value || null }
                      : current,
                  )
                }
              />
            </label>

            <label className="flex flex-col gap-1 text-sm">
              <span className="font-medium text-zinc-800">Target profile</span>
              <select
                className="rounded-md border border-zinc-300 bg-white px-3 py-2"
                value={draft.selected_profile_id ?? ""}
                onChange={(event) =>
                  setDraft((current) =>
                    current
                      ? { ...current, selected_profile_id: event.target.value || null }
                      : current,
                  )
                }
              >
                <option value="">Select a profile</option>
                {profiles.map((profile) => (
                  <option key={profile.id} value={profile.id}>
                    {profile.profile_name} — {profile.name}
                    {recommendation?.recommended_profile_id === profile.id ? " (recommended)" : ""}
                  </option>
                ))}
              </select>
              {recommendation ? (
                <p className="text-xs text-zinc-500">
                  Suggested match score {recommendation.match_score ?? "n/a"}:{" "}
                  {recommendation.match_reason || "n/a"}
                  {recommendation.validation_rejected
                    ? " (raw recommended ID was rejected as unknown/inactive)"
                    : ""}
                </p>
              ) : null}
            </label>
          </div>

          <div className="rounded-md border border-zinc-200">
            <button
              type="button"
              className="flex w-full items-center justify-between px-3 py-2 text-left text-sm font-medium"
              onClick={() => setEvidenceOpen((value) => !value)}
            >
              Field evidence
              <span className="text-xs text-zinc-500">{evidenceOpen ? "Hide" : "Show"}</span>
            </button>
            {evidenceOpen ? (
              <ul className="space-y-2 border-t border-zinc-200 px-3 py-3 text-xs text-zinc-700">
                {(extraction.field_evidence || []).length ? (
                  extraction.field_evidence.map((item) => (
                    <li key={`${item.field_name}-${item.source_quote}`} className="rounded bg-zinc-50 px-2 py-2">
                      <div className="font-medium">{item.field_name}</div>
                      <div className="mt-1 text-zinc-600">&ldquo;{item.source_quote}&rdquo;</div>
                    </li>
                  ))
                ) : (
                  <li className="text-zinc-500">No evidence quotes returned.</li>
                )}
              </ul>
            ) : null}
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-end gap-2 border-t border-zinc-200 px-5 py-4">
          <button
            type="button"
            onClick={onClose}
            className="rounded-md border border-zinc-300 bg-white px-3 py-1.5 text-sm"
            disabled={busy}
          >
            Close
          </button>
          <button
            type="button"
            onClick={() => void onSave()}
            className="rounded-md border border-zinc-300 bg-white px-3 py-1.5 text-sm disabled:opacity-50"
            disabled={busy}
          >
            {busy ? "Saving…" : "Save Reviewed Data"}
          </button>
          <button
            type="button"
            onClick={() => void runConfirm()}
            className="rounded-md bg-emerald-700 px-3 py-1.5 text-sm text-white disabled:opacity-50"
            disabled={busy || !draft.selected_profile_id}
          >
            Confirm Import
          </button>
        </div>
      </div>
    </div>
  );
}
