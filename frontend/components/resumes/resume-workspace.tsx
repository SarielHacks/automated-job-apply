"use client";

import { useEffect, useMemo, useState } from "react";
import {
  downloadResumeUrl,
  listProfileResumes,
  listProfiles,
  optimizeResume,
  parseResume,
  scoreResume,
  updateStructuredResume,
  uploadResume,
} from "@/lib/api";
import type {
  AtsScoreResult,
  Profile,
  ResumeVersion,
  StructuredResumeData,
} from "@/types/resume";

type Props = {
  initialProfileId?: string;
};

function versionBadge(resume: ResumeVersion): string {
  if (resume.is_original || resume.version_type === "original") return "Original";
  if (resume.version_type === "optimized") return `Optimized v${resume.version_number}`;
  return `${resume.version_type} v${resume.version_number}`;
}

function summarizeStructured(data: StructuredResumeData): string[] {
  return [
    `Name: ${data.basics?.name ?? "—"}`,
    `Email: ${data.basics?.email ?? "—"}`,
    `Summary: ${(data.basics?.summary ?? "").slice(0, 120) || "—"}`,
    `Skills groups: ${data.skills?.length ?? 0}`,
    `Work roles: ${data.work?.length ?? 0}`,
    `Education: ${data.education?.length ?? 0}`,
    `Certifications: ${data.certifications?.length ?? 0}`,
  ];
}

export function ResumeWorkspace({ initialProfileId }: Props) {
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [selectedProfileId, setSelectedProfileId] = useState(initialProfileId ?? "");
  const [resumes, setResumes] = useState<ResumeVersion[]>([]);
  const [selectedResumeId, setSelectedResumeId] = useState("");
  const [compareResumeId, setCompareResumeId] = useState("");
  const [draftJson, setDraftJson] = useState("");
  const [atsResult, setAtsResult] = useState<AtsScoreResult | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const selectedResume = useMemo(
    () => resumes.find((resume) => resume.id === selectedResumeId) ?? null,
    [resumes, selectedResumeId],
  );

  const compareResume = useMemo(
    () => resumes.find((resume) => resume.id === compareResumeId) ?? null,
    [resumes, compareResumeId],
  );

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const loaded = await listProfiles();
        if (cancelled) return;
        setProfiles(loaded);
        setSelectedProfileId((current) => {
          if (current && loaded.some((profile) => profile.id === current)) return current;
          if (initialProfileId && loaded.some((profile) => profile.id === initialProfileId)) {
            return initialProfileId;
          }
          return loaded[0]?.id ?? "";
        });
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load profiles");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [initialProfileId]);

  useEffect(() => {
    if (!selectedProfileId) {
      setResumes([]);
      setSelectedResumeId("");
      setCompareResumeId("");
      setAtsResult(null);
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        const loaded = await listProfileResumes(selectedProfileId);
        if (cancelled) return;
        setResumes(loaded);
        setSelectedResumeId((current) => {
          if (current && loaded.some((item) => item.id === current)) return current;
          return loaded[0]?.id ?? "";
        });
        setError(null);
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load resumes");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [selectedProfileId]);

  useEffect(() => {
    if (!selectedResume) {
      setDraftJson("");
      setAtsResult(null);
      return;
    }
    setDraftJson(JSON.stringify(selectedResume.structured_data, null, 2));
    setAtsResult(null);
  }, [selectedResume]);

  async function refreshResumes(nextSelectedId?: string) {
    if (!selectedProfileId) return;
    const loaded = await listProfileResumes(selectedProfileId);
    setResumes(loaded);
    if (nextSelectedId) setSelectedResumeId(nextSelectedId);
  }

  async function onUpload(fileList: FileList | null) {
    if (!selectedProfileId || !fileList?.[0]) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const uploaded = await uploadResume(selectedProfileId, fileList[0]);
      setMessage(`Uploaded and parsed ${fileList[0].name}`);
      await refreshResumes(uploaded.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setBusy(false);
    }
  }

  async function onReparse() {
    if (!selectedResumeId) return;
    setBusy(true);
    setError(null);
    try {
      const parsed = await parseResume(selectedResumeId);
      setMessage("Resume re-parsed from the immutable original file");
      setResumes((current) => current.map((item) => (item.id === parsed.id ? parsed : item)));
      setDraftJson(JSON.stringify(parsed.structured_data, null, 2));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Parse failed");
    } finally {
      setBusy(false);
    }
  }

  async function onSaveStructured() {
    if (!selectedResumeId) return;
    setBusy(true);
    setError(null);
    try {
      const structured_data = JSON.parse(draftJson) as StructuredResumeData;
      const updated = await updateStructuredResume(selectedResumeId, structured_data);
      setMessage("Structured resume corrections saved");
      setResumes((current) => current.map((item) => (item.id === updated.id ? updated : item)));
      setDraftJson(JSON.stringify(updated.structured_data, null, 2));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Save failed");
    } finally {
      setBusy(false);
    }
  }

  async function onScore() {
    if (!selectedResumeId) return;
    setBusy(true);
    setError(null);
    try {
      const result = await scoreResume(selectedResumeId);
      setAtsResult(result);
      setResumes((current) =>
        current.map((item) => (item.id === result.resume.id ? result.resume : item)),
      );
      setMessage(
        result.meets_target
          ? `ATS score ${result.ats_score}/100 meets the 80+ target`
          : `ATS score ${result.ats_score}/100 — below the 80+ optimisation target`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "ATS scoring failed");
    } finally {
      setBusy(false);
    }
  }

  async function onOptimize() {
    if (!selectedResumeId) return;
    setBusy(true);
    setError(null);
    try {
      const result = await optimizeResume(selectedResumeId);
      setMessage(
        `Created optimized PDF (ATS ${result.ats_score ?? "n/a"}). ${result.changes_summary.join(" ")}`,
      );
      setCompareResumeId(selectedResumeId);
      await refreshResumes(result.optimized_resume.id);
      const scored = await scoreResume(result.optimized_resume.id);
      setAtsResult(scored);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Optimization failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-end gap-4">
        <label className="flex min-w-64 flex-col gap-2 text-sm">
          <span className="font-medium text-zinc-800">Candidate profile</span>
          <select
            className="rounded-md border border-zinc-300 bg-white px-3 py-2"
            value={selectedProfileId}
            onChange={(event) => setSelectedProfileId(event.target.value)}
          >
            {profiles.length === 0 ? <option value="">No active profiles</option> : null}
            {profiles.map((profile) => (
              <option key={profile.id} value={profile.id}>
                {profile.profile_name} — {profile.name}
              </option>
            ))}
          </select>
        </label>

        <label className="flex flex-col gap-2 text-sm">
          <span className="font-medium text-zinc-800">Upload original PDF/DOCX</span>
          <input
            type="file"
            accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            className="block text-sm text-zinc-600"
            disabled={!selectedProfileId || busy}
            onChange={(event) => {
              void onUpload(event.target.files);
              event.target.value = "";
            }}
          />
        </label>
      </div>

      {error ? <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p> : null}
      {message ? <p className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-800">{message}</p> : null}

      <div className="grid gap-8 lg:grid-cols-[260px_minmax(0,1fr)]">
        <aside className="space-y-3">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-zinc-500">Version history</h2>
          {resumes.length === 0 ? (
            <p className="text-sm text-zinc-500">No resumes uploaded for this profile yet.</p>
          ) : (
            <ul className="space-y-2">
              {resumes.map((resume) => (
                <li key={resume.id}>
                  <button
                    type="button"
                    onClick={() => setSelectedResumeId(resume.id)}
                    className={`w-full rounded-md px-3 py-2 text-left text-sm ${
                      resume.id === selectedResumeId
                        ? "bg-zinc-900 text-white"
                        : "bg-white text-zinc-700 ring-1 ring-zinc-200 hover:bg-zinc-50"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium">{versionBadge(resume)}</span>
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] uppercase tracking-wide ${
                          resume.is_original || resume.version_type === "original"
                            ? "bg-sky-100 text-sky-800"
                            : "bg-amber-100 text-amber-900"
                        }`}
                      >
                        {resume.version_type}
                      </span>
                    </div>
                    <div className="mt-1 text-xs opacity-80">
                      {resume.structured_data?.basics?.name || "Unnamed"}
                      {resume.ats_score != null ? ` · ATS ${resume.ats_score}` : ""}
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </aside>

        <section className="space-y-4">
          <div className="flex flex-wrap items-center gap-3">
            <h2 className="text-lg font-semibold tracking-tight">Structured Resume Review</h2>
            {selectedResume ? (
              <>
                <button
                  type="button"
                  onClick={() => void onReparse()}
                  className="rounded-md bg-zinc-900 px-3 py-1.5 text-sm text-white"
                  disabled={busy}
                >
                  Re-parse original
                </button>
                <button
                  type="button"
                  onClick={() => void onSaveStructured()}
                  className="rounded-md border border-zinc-300 bg-white px-3 py-1.5 text-sm"
                  disabled={busy}
                >
                  Save corrections
                </button>
                <button
                  type="button"
                  onClick={() => void onScore()}
                  className="rounded-md border border-zinc-300 bg-white px-3 py-1.5 text-sm"
                  disabled={busy}
                >
                  Calculate ATS Score
                </button>
                <button
                  type="button"
                  onClick={() => void onOptimize()}
                  className="rounded-md border border-emerald-700 bg-emerald-700 px-3 py-1.5 text-sm text-white"
                  disabled={busy}
                >
                  Generate Optimized PDF
                </button>
                <a
                  href={downloadResumeUrl(selectedResume.id)}
                  className="rounded-md border border-zinc-300 bg-white px-3 py-1.5 text-sm"
                >
                  Download file
                </a>
              </>
            ) : null}
          </div>

          {selectedResume ? (
            <>
              {atsResult && atsResult.resume_id === selectedResume.id ? (
                <div className="space-y-3 rounded-md border border-zinc-200 bg-white p-4">
                  <div className="flex flex-wrap items-end justify-between gap-3">
                    <div>
                      <h3 className="text-sm font-semibold text-zinc-900">ATS breakdown</h3>
                      <p className="text-xs text-zinc-500">{atsResult.disclaimer}</p>
                    </div>
                    <div className="text-right">
                      <div
                        className={`text-2xl font-semibold ${
                          atsResult.meets_target ? "text-emerald-700" : "text-amber-700"
                        }`}
                      >
                        {atsResult.ats_score}
                        <span className="text-sm font-normal text-zinc-500"> / 100</span>
                      </div>
                      <div className="text-xs text-zinc-500">
                        Target {atsResult.target_score}+ {atsResult.meets_target ? "met" : "not met"}
                      </div>
                    </div>
                  </div>
                  <div className="grid gap-3 md:grid-cols-2">
                    {atsResult.categories.map((category) => {
                      const ratio = category.max_score ? category.score / category.max_score : 0;
                      const weak = ratio < 0.8;
                      return (
                        <div
                          key={category.category}
                          className={`rounded-md border px-3 py-2 ${
                            weak ? "border-amber-200 bg-amber-50" : "border-zinc-200 bg-zinc-50"
                          }`}
                        >
                          <div className="flex items-center justify-between gap-2 text-sm font-medium">
                            <span>{category.category}</span>
                            <span>
                              {category.score}/{category.max_score}
                            </span>
                          </div>
                          <div className="mt-2 h-1.5 overflow-hidden rounded bg-zinc-200">
                            <div
                              className={`h-full ${weak ? "bg-amber-500" : "bg-emerald-600"}`}
                              style={{ width: `${Math.max(0, Math.min(100, ratio * 100))}%` }}
                            />
                          </div>
                          {category.recommendations.length ? (
                            <ul className="mt-2 list-disc space-y-1 pl-4 text-xs text-zinc-700">
                              {category.recommendations.slice(0, 2).map((item) => (
                                <li key={item}>{item}</li>
                              ))}
                            </ul>
                          ) : null}
                        </div>
                      );
                    })}
                  </div>
                </div>
              ) : null}

              {selectedResume.structured_data.parsing_warnings?.length ? (
                <div className="rounded-md border border-amber-200 bg-amber-50 px-4 py-3">
                  <h3 className="text-sm font-semibold text-amber-900">Parsing warnings</h3>
                  <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-amber-900">
                    {selectedResume.structured_data.parsing_warnings.map((warning) => (
                      <li key={warning}>{warning}</li>
                    ))}
                  </ul>
                </div>
              ) : (
                <p className="text-sm text-zinc-500">No parsing warnings for the current structured data.</p>
              )}

              <div className="rounded-md border border-zinc-200 bg-white p-4">
                <div className="flex flex-wrap items-end gap-3">
                  <label className="flex min-w-56 flex-col gap-1 text-sm">
                    <span className="font-medium text-zinc-800">Compare with version</span>
                    <select
                      className="rounded-md border border-zinc-300 bg-white px-3 py-2"
                      value={compareResumeId}
                      onChange={(event) => setCompareResumeId(event.target.value)}
                    >
                      <option value="">None</option>
                      {resumes
                        .filter((resume) => resume.id !== selectedResume.id)
                        .map((resume) => (
                          <option key={resume.id} value={resume.id}>
                            {versionBadge(resume)}
                          </option>
                        ))}
                    </select>
                  </label>
                </div>
                {compareResume ? (
                  <div className="mt-4 grid gap-4 md:grid-cols-2">
                    <div>
                      <h4 className="text-sm font-semibold">Selected · {versionBadge(selectedResume)}</h4>
                      <ul className="mt-2 space-y-1 text-xs text-zinc-700">
                        {summarizeStructured(selectedResume.structured_data).map((line) => (
                          <li key={`sel-${line}`}>{line}</li>
                        ))}
                      </ul>
                    </div>
                    <div>
                      <h4 className="text-sm font-semibold">Compared · {versionBadge(compareResume)}</h4>
                      <ul className="mt-2 space-y-1 text-xs text-zinc-700">
                        {summarizeStructured(compareResume.structured_data).map((line) => (
                          <li key={`cmp-${line}`}>{line}</li>
                        ))}
                      </ul>
                    </div>
                  </div>
                ) : (
                  <p className="mt-2 text-xs text-zinc-500">
                    Select another version to compare structured summaries (Original vs Optimized).
                  </p>
                )}
              </div>

              <textarea
                value={draftJson}
                onChange={(event) => setDraftJson(event.target.value)}
                spellCheck={false}
                className="min-h-[420px] w-full rounded-md border border-zinc-300 bg-white p-4 font-mono text-xs leading-5 text-zinc-800"
              />
              <p className="text-xs text-zinc-500">
                File path: <code>{selectedResume.file_path}</code>
                {selectedResume.ats_score != null ? ` · Stored ATS score: ${selectedResume.ats_score}` : ""}
              </p>
            </>
          ) : (
            <p className="text-sm text-zinc-500">Select a profile and upload a resume to begin review.</p>
          )}
        </section>
      </div>
    </div>
  );
}
