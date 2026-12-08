"use client";

import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  evaluateJobForProfile,
  listJobEvaluations,
  listJobs,
  listProfiles,
  tailorResumeForEvaluation,
  type Evaluation,
  type JobPosting,
} from "@/lib/api";
import type { Profile } from "@/types/resume";

export function JobsWorkspace() {
  const searchParams = useSearchParams();
  const initialJobId = searchParams.get("jobId") ?? "";
  const [jobs, setJobs] = useState<JobPosting[]>([]);
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [selectedJobId, setSelectedJobId] = useState(initialJobId);
  const [evaluations, setEvaluations] = useState<Evaluation[]>([]);
  const [selectedProfileId, setSelectedProfileId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const selectedJob = useMemo(
    () => jobs.find((job) => job.id === selectedJobId) ?? null,
    [jobs, selectedJobId],
  );

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [jobRows, profileRows] = await Promise.all([listJobs(), listProfiles()]);
        if (cancelled) return;
        setJobs(jobRows);
        setProfiles(profileRows);
        setSelectedProfileId(profileRows[0]?.id ?? "");
        setSelectedJobId((current) => {
          if (current && jobRows.some((job) => job.id === current)) return current;
          if (initialJobId && jobRows.some((job) => job.id === initialJobId)) return initialJobId;
          return jobRows[0]?.id ?? "";
        });
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load jobs");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [initialJobId]);

  useEffect(() => {
    if (!selectedJobId) {
      setEvaluations([]);
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        const rows = await listJobEvaluations(selectedJobId);
        if (!cancelled) setEvaluations(rows);
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load evaluations");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [selectedJobId]);

  async function onEvaluate() {
    if (!selectedJobId || !selectedProfileId) return;
    setBusy(true);
    setError(null);
    try {
      const evaluation = await evaluateJobForProfile(selectedJobId, selectedProfileId);
      setMessage(`Evaluation ready (score ${evaluation.match_score}).`);
      setEvaluations(await listJobEvaluations(selectedJobId));
      setJobs(await listJobs());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Evaluate failed");
    } finally {
      setBusy(false);
    }
  }

  async function onTailor(evaluationId: string) {
    setBusy(true);
    setError(null);
    try {
      const result = await tailorResumeForEvaluation(evaluationId);
      setMessage(
        `Created job-specific resume v${result.resume.version_number} linked to job ${result.resume.source_job_id}.`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Tailor resume failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Jobs</h1>
        <p className="mt-2 max-w-2xl text-zinc-600">
          Canonical job postings are shared globally. Evaluations and tailored resumes stay profile-specific.
        </p>
      </div>

      {error ? <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p> : null}
      {message ? <p className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-800">{message}</p> : null}

      <div className="grid gap-6 lg:grid-cols-[280px_minmax(0,1fr)]">
        <aside className="space-y-2">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-zinc-500">Canonical jobs</h2>
          {jobs.length === 0 ? (
            <p className="text-sm text-zinc-500">No confirmed jobs yet.</p>
          ) : (
            <ul className="space-y-2">
              {jobs.map((job) => (
                <li key={job.id}>
                  <button
                    type="button"
                    onClick={() => setSelectedJobId(job.id)}
                    className={`w-full rounded-md px-3 py-2 text-left text-sm ${
                      job.id === selectedJobId
                        ? "bg-zinc-900 text-white"
                        : "bg-white text-zinc-700 ring-1 ring-zinc-200 hover:bg-zinc-50"
                    }`}
                  >
                    <div className="font-medium">{job.job_title}</div>
                    <div className="text-xs opacity-80">
                      {job.company_name} · {job.evaluation_count} eval
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </aside>

        <section className="space-y-4">
          {selectedJob ? (
            <>
              <div className="rounded-md border border-zinc-200 bg-white p-4">
                <h2 className="text-lg font-semibold">{selectedJob.job_title}</h2>
                <p className="text-sm text-zinc-600">
                  {selectedJob.company_name}
                  {selectedJob.location ? ` · ${selectedJob.location}` : ""}
                </p>
                {selectedJob.canonical_url ? (
                  <a
                    href={selectedJob.canonical_url}
                    target="_blank"
                    rel="noreferrer"
                    className="mt-2 inline-block text-xs text-sky-700 underline"
                  >
                    {selectedJob.canonical_url}
                  </a>
                ) : null}
                <p className="mt-3 text-sm text-zinc-700">
                  {(selectedJob.job_description || "").slice(0, 400) || "No description stored."}
                </p>
              </div>

              <div className="flex flex-wrap items-end gap-3">
                <label className="flex min-w-56 flex-col gap-1 text-sm">
                  <span className="font-medium">Evaluate for profile</span>
                  <select
                    className="rounded-md border border-zinc-300 bg-white px-3 py-2"
                    value={selectedProfileId}
                    onChange={(event) => setSelectedProfileId(event.target.value)}
                  >
                    {profiles.map((profile) => (
                      <option key={profile.id} value={profile.id}>
                        {profile.profile_name} — {profile.name}
                      </option>
                    ))}
                  </select>
                </label>
                <button
                  type="button"
                  onClick={() => void onEvaluate()}
                  disabled={busy || !selectedProfileId}
                  className="rounded-md bg-zinc-900 px-3 py-2 text-sm text-white disabled:opacity-50"
                >
                  Evaluate
                </button>
              </div>

              <div className="overflow-x-auto rounded-md border border-zinc-200 bg-white">
                <table className="min-w-full text-left text-sm">
                  <thead className="border-b border-zinc-200 bg-zinc-50 text-xs uppercase tracking-wide text-zinc-500">
                    <tr>
                      <th className="px-3 py-2">Profile</th>
                      <th className="px-3 py-2">Score</th>
                      <th className="px-3 py-2">Eligibility</th>
                      <th className="px-3 py-2">Missing</th>
                      <th className="px-3 py-2">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {evaluations.map((evaluation) => {
                      const profile = profiles.find((item) => item.id === evaluation.profile_id);
                      return (
                        <tr key={evaluation.id} className="border-b border-zinc-100">
                          <td className="px-3 py-2">
                            {profile?.profile_name ?? evaluation.profile_id.slice(0, 8)}
                          </td>
                          <td className="px-3 py-2">{evaluation.match_score}</td>
                          <td className="px-3 py-2">{evaluation.eligibility_status}</td>
                          <td className="px-3 py-2 text-xs text-zinc-600">
                            {(evaluation.missing_skills || []).slice(0, 4).join(", ") || "—"}
                          </td>
                          <td className="px-3 py-2">
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => void onTailor(evaluation.id)}
                              className="rounded-md border border-zinc-300 px-2 py-1 text-xs hover:bg-zinc-50 disabled:opacity-50"
                            >
                              Tailor resume
                            </button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </>
          ) : (
            <p className="text-sm text-zinc-500">Confirm an import to create the first canonical job.</p>
          )}
        </section>
      </div>
    </div>
  );
}
