"use client";

import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  evaluateJobForProfile,
  listJobEvaluations,
  listJobs,
  listProfiles,
  recalculateProfilePriorities,
  tailorResumeForEvaluation,
  type Evaluation,
  type JobPosting,
} from "@/lib/api";
import type { Profile } from "@/types/resume";
import { ApplicantCountBadge, PriorityTierBadge } from "@/components/jobs/priority-badge";

export function JobsWorkspace() {
  const searchParams = useSearchParams();
  const initialJobId = searchParams.get("jobId") ?? "";
  const [jobs, setJobs] = useState<JobPosting[]>([]);
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [selectedJobId, setSelectedJobId] = useState(initialJobId);
  const [evaluations, setEvaluations] = useState<Evaluation[]>([]);
  const [selectedProfileId, setSelectedProfileId] = useState("");
  const [selectedEvaluationId, setSelectedEvaluationId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const selectedJob = useMemo(
    () => jobs.find((job) => job.id === selectedJobId) ?? null,
    [jobs, selectedJobId],
  );

  const selectedEvaluation = useMemo(
    () => evaluations.find((item) => item.id === selectedEvaluationId) ?? evaluations[0] ?? null,
    [evaluations, selectedEvaluationId],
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
      setSelectedEvaluationId("");
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        const rows = await listJobEvaluations(selectedJobId);
        if (!cancelled) {
          setEvaluations(rows);
          setSelectedEvaluationId(rows[0]?.id ?? "");
        }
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
      setMessage(
        `Evaluation ready — priority ${evaluation.priority_tier ?? "n/a"} (${evaluation.priority_score}).`,
      );
      const rows = await listJobEvaluations(selectedJobId);
      setEvaluations(rows);
      setSelectedEvaluationId(evaluation.id);
      setJobs(await listJobs());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Evaluate failed");
    } finally {
      setBusy(false);
    }
  }

  async function onRecalculate() {
    if (!selectedProfileId) return;
    setBusy(true);
    setError(null);
    try {
      await recalculateProfilePriorities(selectedProfileId);
      if (selectedJobId) {
        const rows = await listJobEvaluations(selectedJobId);
        setEvaluations(rows);
      }
      setJobs(await listJobs());
      setMessage("Priorities recalculated for the selected profile (freshness + competition).");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Recalculate failed");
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

  const breakdown = selectedEvaluation?.priority_breakdown;
  const factors = breakdown?.factors;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Jobs</h1>
        <p className="mt-2 max-w-2xl text-zinc-600">
          Canonical job postings are shared globally. Priority tiers combine match, competition,
          freshness, location, and experience fit.
        </p>
      </div>

      {error ? <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p> : null}
      {message ? <p className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-800">{message}</p> : null}

      <div className="grid gap-6 lg:grid-cols-[300px_minmax(0,1fr)]">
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
                    <div className={`mt-1 ${job.id === selectedJobId ? "opacity-90" : ""}`}>
                      <ApplicantCountBadge
                        count={job.applicant_count}
                        isEstimate={job.applicant_count_is_estimate}
                      />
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
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <h2 className="text-lg font-semibold">{selectedJob.job_title}</h2>
                    <p className="text-sm text-zinc-600">
                      {selectedJob.company_name}
                      {selectedJob.location ? ` · ${selectedJob.location}` : ""}
                    </p>
                  </div>
                  <ApplicantCountBadge
                    count={selectedJob.applicant_count}
                    isEstimate={selectedJob.applicant_count_is_estimate}
                  />
                </div>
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
                <button
                  type="button"
                  onClick={() => void onRecalculate()}
                  disabled={busy || !selectedProfileId}
                  className="rounded-md border border-zinc-300 bg-white px-3 py-2 text-sm text-zinc-800 hover:bg-zinc-50 disabled:opacity-50"
                >
                  Recalculate Priorities
                </button>
              </div>

              <div className="overflow-x-auto rounded-md border border-zinc-200 bg-white">
                <table className="min-w-full text-left text-sm">
                  <thead className="border-b border-zinc-200 bg-zinc-50 text-xs uppercase tracking-wide text-zinc-500">
                    <tr>
                      <th className="px-3 py-2">Profile</th>
                      <th className="px-3 py-2">Priority</th>
                      <th className="px-3 py-2">Match</th>
                      <th className="px-3 py-2">Applicants</th>
                      <th className="px-3 py-2">Eligibility</th>
                      <th className="px-3 py-2">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {evaluations.map((evaluation) => {
                      const profile = profiles.find((item) => item.id === evaluation.profile_id);
                      const selected = selectedEvaluation?.id === evaluation.id;
                      return (
                        <tr
                          key={evaluation.id}
                          className={`border-b border-zinc-100 ${selected ? "bg-zinc-50" : ""}`}
                        >
                          <td className="px-3 py-2">
                            <button
                              type="button"
                              className="text-left font-medium hover:underline"
                              onClick={() => setSelectedEvaluationId(evaluation.id)}
                            >
                              {profile?.profile_name ?? evaluation.profile_id.slice(0, 8)}
                            </button>
                          </td>
                          <td className="px-3 py-2">
                            <PriorityTierBadge
                              tier={evaluation.priority_tier}
                              score={evaluation.priority_score}
                            />
                          </td>
                          <td className="px-3 py-2">{evaluation.match_score}</td>
                          <td className="px-3 py-2">
                            <ApplicantCountBadge
                              count={evaluation.applicant_count ?? selectedJob.applicant_count}
                              isEstimate={
                                evaluation.applicant_count_is_estimate ??
                                selectedJob.applicant_count_is_estimate
                              }
                            />
                          </td>
                          <td className="px-3 py-2">{evaluation.eligibility_status}</td>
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

              {selectedEvaluation ? (
                <div className="rounded-md border border-zinc-200 bg-white p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="text-sm font-semibold uppercase tracking-wide text-zinc-500">
                      Priority breakdown
                    </h3>
                    <PriorityTierBadge
                      tier={selectedEvaluation.priority_tier}
                      score={selectedEvaluation.priority_score}
                    />
                  </div>
                  {factors ? (
                    <dl className="mt-3 grid gap-2 sm:grid-cols-2">
                      <div className="rounded-md bg-zinc-50 px-3 py-2 text-sm">
                        <dt className="text-xs uppercase tracking-wide text-zinc-500">Match (45%)</dt>
                        <dd className="font-medium">{factors.match_score ?? selectedEvaluation.match_score}</dd>
                      </div>
                      <div className="rounded-md bg-zinc-50 px-3 py-2 text-sm">
                        <dt className="text-xs uppercase tracking-wide text-zinc-500">
                          Competition (25%)
                        </dt>
                        <dd className="font-medium">
                          {factors.competition_score ?? "—"}
                          {factors.competition_label ? (
                            <span className="ml-1 text-xs font-normal text-zinc-500">
                              {factors.competition_label}
                            </span>
                          ) : null}
                        </dd>
                      </div>
                      <div className="rounded-md bg-zinc-50 px-3 py-2 text-sm">
                        <dt className="text-xs uppercase tracking-wide text-zinc-500">
                          Freshness (15%)
                        </dt>
                        <dd className="font-medium">
                          {factors.freshness_score ?? "—"}
                          {factors.freshness_label ? (
                            <span className="ml-1 text-xs font-normal text-zinc-500">
                              {factors.freshness_label}
                            </span>
                          ) : null}
                        </dd>
                      </div>
                      <div className="rounded-md bg-zinc-50 px-3 py-2 text-sm">
                        <dt className="text-xs uppercase tracking-wide text-zinc-500">
                          Location / work-mode (10%)
                        </dt>
                        <dd className="font-medium">
                          {factors.location_score ?? "—"}
                          {factors.location_label ? (
                            <span className="ml-1 text-xs font-normal text-zinc-500">
                              {factors.location_label}
                            </span>
                          ) : null}
                        </dd>
                      </div>
                      <div className="rounded-md bg-zinc-50 px-3 py-2 text-sm sm:col-span-2">
                        <dt className="text-xs uppercase tracking-wide text-zinc-500">
                          Experience (5%)
                        </dt>
                        <dd className="font-medium">
                          {factors.experience_score ?? "—"}
                          {factors.experience_label ? (
                            <span className="ml-1 text-xs font-normal text-zinc-500">
                              {factors.experience_label}
                            </span>
                          ) : null}
                        </dd>
                      </div>
                    </dl>
                  ) : (
                    <p className="mt-2 text-sm text-zinc-500">
                      Evaluate or recalculate to generate a transparent priority breakdown.
                    </p>
                  )}
                  {breakdown?.estimate_note ? (
                    <p className="mt-3 text-xs text-violet-800">{breakdown.estimate_note}</p>
                  ) : null}
                  {breakdown?.explanation ? (
                    <p className="mt-2 text-xs leading-relaxed text-zinc-600">{breakdown.explanation}</p>
                  ) : null}
                </div>
              ) : null}
            </>
          ) : (
            <p className="text-sm text-zinc-500">Confirm an import to create the first canonical job.</p>
          )}
        </section>
      </div>
    </div>
  );
}
