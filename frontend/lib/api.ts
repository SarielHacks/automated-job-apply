import type { ImportSourceType, JobImport } from "@/types/import";
import type {
  AtsScoreResult,
  OptimizeResumeResult,
  Profile,
  ResumeVersion,
  StructuredResumeData,
} from "@/types/resume";

export const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000/api/v1";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, init);
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const payload = await response.json();
      detail = payload.detail ? JSON.stringify(payload.detail) : detail;
    } catch {
      // keep status text
    }
    throw new Error(detail);
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return response.json() as Promise<T>;
}

export function listProfiles(): Promise<Profile[]> {
  return request<Profile[]>("/profiles");
}

export function listProfileResumes(profileId: string): Promise<ResumeVersion[]> {
  return request<ResumeVersion[]>(`/profiles/${profileId}/resumes`);
}

export function getResume(resumeId: string): Promise<ResumeVersion> {
  return request<ResumeVersion>(`/resumes/${resumeId}`);
}

export async function uploadResume(profileId: string, file: File): Promise<ResumeVersion> {
  const body = new FormData();
  body.append("file", file);
  return request<ResumeVersion>(`/profiles/${profileId}/resumes`, {
    method: "POST",
    body,
  });
}

export function parseResume(resumeId: string): Promise<ResumeVersion> {
  return request<ResumeVersion>(`/resumes/${resumeId}/parse`, { method: "POST" });
}

export function updateStructuredResume(
  resumeId: string,
  structured_data: StructuredResumeData,
): Promise<ResumeVersion> {
  return request<ResumeVersion>(`/resumes/${resumeId}/structured`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ structured_data }),
  });
}

export function scoreResume(resumeId: string): Promise<AtsScoreResult> {
  return request<AtsScoreResult>(`/resumes/${resumeId}/score`, { method: "POST" });
}

export function optimizeResume(resumeId: string): Promise<OptimizeResumeResult> {
  return request<OptimizeResumeResult>(`/resumes/${resumeId}/optimize`, { method: "POST" });
}

export function downloadResumeUrl(resumeId: string): string {
  return `${API_BASE_URL}/resumes/${resumeId}/download`;
}

export function listImports(): Promise<JobImport[]> {
  return request<JobImport[]>("/imports");
}

export function getImport(importId: string): Promise<JobImport> {
  return request<JobImport>(`/imports/${importId}`);
}

export function createImport(source_type: ImportSourceType): Promise<JobImport> {
  return request<JobImport>("/imports", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ source_type }),
  });
}

export async function uploadImportFiles(
  importId: string,
  files: File[],
  sourceHint?: string,
): Promise<JobImport> {
  const body = new FormData();
  for (const file of files) {
    body.append("files", file);
  }
  if (sourceHint) {
    body.append("source_hint", sourceHint);
  }
  return request<JobImport>(`/imports/${importId}/files`, {
    method: "POST",
    body,
  });
}

export function attachImportText(importId: string, text: string): Promise<JobImport> {
  return request<JobImport>(`/imports/${importId}/text`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text }),
  });
}

export function attachImportUrl(importId: string, url: string): Promise<JobImport> {
  return request<JobImport>(`/imports/${importId}/url`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url }),
  });
}

export function abandonImport(importId: string): Promise<JobImport> {
  return request<JobImport>(`/imports/${importId}`, { method: "DELETE" });
}
