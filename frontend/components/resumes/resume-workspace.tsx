"use client";

import { useEffect, useMemo, useState, useTransition } from "react";
import {
  downloadResumeUrl,
  listProfileResumes,
  listProfiles,
  parseResume,
  updateStructuredResume,
  uploadResume,
} from "@/lib/api";
import type { Profile, ResumeVersion, StructuredResumeData } from "@/types/resume";

type Props = {
  initialProfileId?: string;
};

export function ResumeWorkspace({ initialProfileId }: Props) {
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [selectedProfileId, setSelectedProfileId] = useState(initialProfileId ?? "");
  const [resumes, setResumes] = useState<ResumeVersion[]>([]);
  const [selectedResumeId, setSelectedResumeId] = useState("");
  const [draftJson, setDraftJson] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  const selectedResume = useMemo(
    () => resumes.find((resume) => resume.id === selectedResumeId) ?? null,
    [resumes, selectedResumeId],
  );

  useEffect(() => {
    let cancelled = false;
    startTransition(async () => {
      try {
        const loaded = await listProfiles();
        if (cancelled) return;
        setProfiles(loaded);
        setSelectedProfileId((current) => {
          if (current && loaded.some((profile) => profile.id === current)) {
            return current;
          }
          if (initialProfileId && loaded.some((profile) => profile.id === initialProfileId)) {
            return initialProfileId;
          }
          return loaded[0]?.id ?? "";
        });
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load profiles");
        }
      }
    });
    return () => {
      cancelled = true;
    };
  }, [initialProfileId]);

  useEffect(() => {
    if (!selectedProfileId) {
      setResumes([]);
      setSelectedResumeId("");
      return;
    }
    startTransition(async () => {
      try {
        const loaded = await listProfileResumes(selectedProfileId);
        setResumes(loaded);
        setSelectedResumeId((current) => {
          if (current && loaded.some((item) => item.id === current)) {
            return current;
          }
          return loaded[0]?.id ?? "";
        });
        setError(null);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load resumes");
      }
    });
  }, [selectedProfileId]);

  useEffect(() => {
    if (!selectedResume) {
      setDraftJson("");
      return;
    }
    setDraftJson(JSON.stringify(selectedResume.structured_data, null, 2));
  }, [selectedResume]);

  function refreshResumes(nextSelectedId?: string) {
    if (!selectedProfileId) return;
    startTransition(async () => {
      const loaded = await listProfileResumes(selectedProfileId);
      setResumes(loaded);
      if (nextSelectedId) {
        setSelectedResumeId(nextSelectedId);
      }
    });
  }

  async function onUpload(fileList: FileList | null) {
    if (!selectedProfileId || !fileList?.[0]) return;
    setError(null);
    setMessage(null);
    try {
      const uploaded = await uploadResume(selectedProfileId, fileList[0]);
      setMessage(`Uploaded and parsed ${fileList[0].name}`);
      refreshResumes(uploaded.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    }
  }

  async function onReparse() {
    if (!selectedResumeId) return;
    setError(null);
    try {
      const parsed = await parseResume(selectedResumeId);
      setMessage("Resume re-parsed from the immutable original file");
      setResumes((current) => current.map((item) => (item.id === parsed.id ? parsed : item)));
      setDraftJson(JSON.stringify(parsed.structured_data, null, 2));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Parse failed");
    }
  }

  async function onSaveStructured() {
    if (!selectedResumeId) return;
    setError(null);
    try {
      const structured_data = JSON.parse(draftJson) as StructuredResumeData;
      const updated = await updateStructuredResume(selectedResumeId, structured_data);
      setMessage("Structured resume corrections saved");
      setResumes((current) => current.map((item) => (item.id === updated.id ? updated : item)));
      setDraftJson(JSON.stringify(updated.structured_data, null, 2));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Save failed");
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
            disabled={!selectedProfileId || pending}
            onChange={(event) => {
              void onUpload(event.target.files);
              event.target.value = "";
            }}
          />
        </label>
      </div>

      {error ? <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p> : null}
      {message ? <p className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-800">{message}</p> : null}

      <div className="grid gap-8 lg:grid-cols-[240px_minmax(0,1fr)]">
        <aside className="space-y-3">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-zinc-500">Versions</h2>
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
                    <div className="font-medium">
                      v{resume.version_number} · {resume.version_type}
                    </div>
                    <div className="text-xs opacity-80">
                      {resume.is_original ? "original" : "derived"} · {new Date(resume.created_at).toLocaleString()}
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
                >
                  Re-parse original
                </button>
                <button
                  type="button"
                  onClick={() => void onSaveStructured()}
                  className="rounded-md border border-zinc-300 bg-white px-3 py-1.5 text-sm"
                >
                  Save corrections
                </button>
                <a
                  href={downloadResumeUrl(selectedResume.id)}
                  className="rounded-md border border-zinc-300 bg-white px-3 py-1.5 text-sm"
                >
                  Download original
                </a>
              </>
            ) : null}
          </div>

          {selectedResume ? (
            <>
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

              <textarea
                value={draftJson}
                onChange={(event) => setDraftJson(event.target.value)}
                spellCheck={false}
                className="min-h-[420px] w-full rounded-md border border-zinc-300 bg-white p-4 font-mono text-xs leading-5 text-zinc-800"
              />
              <p className="text-xs text-zinc-500">
                Original file path stays immutable: <code>{selectedResume.file_path}</code>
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
