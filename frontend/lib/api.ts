import type {
  DiscoveryRunLog,
  DiscoverySource,
  DiscoverySourceType,
  ProfileSearchConfig,
} from "@/types/discovery";
import type {
  GeminiStatus,
  ImportSourceType,
  JobImport,
  JobImportReviewUpdate,
} from "@/types/import";
import type {
  AtsScoreResult,
  OptimizeResumeResult,
  Profile,
  ResumeVersion,
  StructuredResumeData,
} from "@/types/resume";

export type {
  DiscoveryRunLog,
  DiscoverySource,
  DiscoverySourceType,
  ProfileSearchConfig,
};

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

export function extractImportImages(importId: string): Promise<JobImport> {
  return request<JobImport>(`/imports/${importId}/extract`, { method: "POST" });
}

export function extractImportText(importId: string): Promise<JobImport> {
  return request<JobImport>(`/imports/${importId}/extract-text`, { method: "POST" });
}

export function extractImportUrl(importId: string): Promise<JobImport> {
  return request<JobImport>(`/imports/${importId}/extract-url`, { method: "POST" });
}

export function reviewImport(importId: string, payload: JobImportReviewUpdate): Promise<JobImport> {
  return request<JobImport>(`/imports/${importId}/review`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function getGeminiStatus(): Promise<GeminiStatus> {
  return request<GeminiStatus>("/settings/gemini-status");
}

export function saveGeminiKey(api_key: string): Promise<GeminiStatus> {
  return request<GeminiStatus>("/settings/gemini-key", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ api_key }),
  });
}

export function deleteGeminiKey(): Promise<GeminiStatus> {
  return request<GeminiStatus>("/settings/gemini-key", { method: "DELETE" });
}

export type ConfirmImportPayload = {
  force_create_new?: boolean;
  use_existing_job_id?: string | null;
  profile_id?: string | null;
};

export type ConfirmImportResult = {
  confirmed: boolean;
  duplicate_detected?: boolean;
  match_type?: string;
  match_score?: number;
  match_detail?: string;
  import_id?: string;
  selected_profile_id?: string;
  existing_job?: {
    id: string;
    company_name: string;
    job_title: string;
    location?: string | null;
    canonical_url?: string | null;
  };
  existing_evaluation?: { id: string; match_score: number; eligibility_status: string } | null;
  existing_application?: { id: string; application_status: string } | null;
  job?: { id: string; company_name: string; job_title: string };
  evaluation?: { id: string; profile_id: string; job_id: string; match_score: number; created?: boolean };
};

export function confirmImport(
  importId: string,
  payload: ConfirmImportPayload = {},
): Promise<ConfirmImportResult> {
  return request<ConfirmImportResult>(`/imports/${importId}/confirm`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export type PriorityTier = "very_high" | "high" | "medium" | "lower";

export type PriorityBreakdown = {
  weights?: Record<string, number>;
  factors?: {
    match_score?: number;
    competition_score?: number;
    competition_label?: string;
    freshness_score?: number;
    freshness_label?: string;
    age_days?: number | null;
    location_score?: number;
    location_label?: string;
    experience_score?: number;
    experience_fit?: number;
    experience_label?: string;
  };
  applicant_count?: number | null;
  applicant_count_is_estimate?: boolean;
  estimate_note?: string | null;
  explanation?: string;
};

export type JobPosting = {
  id: string;
  source_job_id: string | null;
  canonical_url: string | null;
  company_name: string;
  job_title: string;
  location: string | null;
  required_skills: string[];
  preferred_skills: string[];
  employment_type: string | null;
  job_description: string | null;
  applicant_count?: number | null;
  applicant_count_is_estimate?: boolean;
  evaluation_count: number;
  created_at: string;
};

export type Evaluation = {
  id: string;
  profile_id: string;
  job_id: string;
  match_score: number;
  match_reason: string;
  matched_skills: string[];
  missing_skills: string[];
  eligibility_status: string;
  priority_score: number;
  priority_tier?: PriorityTier | string | null;
  priority_breakdown?: PriorityBreakdown | null;
  evaluation_status: string;
  created_at: string;
  updated_at: string;
  applicant_count?: number | null;
  applicant_count_is_estimate?: boolean | null;
  job_title?: string | null;
  company_name?: string | null;
};

export type DashboardStats = {
  active_profiles: number;
  canonical_jobs: number;
  evaluations: number;
  pending_imports: number;
  unreviewed_imports: number;
  reviewed_imports: number;
  confirmed_imports: number;
  high_priority_opportunities: number;
  active_discovery_schedules: number;
  jobs_discovered_today: number;
};

export function getDashboardStats(profileId?: string): Promise<DashboardStats> {
  const query = profileId ? `?profile_id=${encodeURIComponent(profileId)}` : "";
  return request<DashboardStats>(`/dashboard/stats${query}`);
}

export function listJobs(): Promise<JobPosting[]> {
  return request<JobPosting[]>("/jobs");
}

export function getJob(jobId: string): Promise<JobPosting> {
  return request<JobPosting>(`/jobs/${jobId}`);
}

export function listJobEvaluations(jobId: string): Promise<Evaluation[]> {
  return request<Evaluation[]>(`/jobs/${jobId}/evaluations`);
}

export function listProfileEvaluations(
  profileId: string,
  priorityTier?: string,
): Promise<Evaluation[]> {
  const query = priorityTier ? `?priority_tier=${encodeURIComponent(priorityTier)}` : "";
  return request<Evaluation[]>(`/profiles/${profileId}/evaluations${query}`);
}

export function recalculateProfilePriorities(profileId: string): Promise<Evaluation[]> {
  return request<Evaluation[]>(`/profiles/${profileId}/evaluations/recalculate-priorities`, {
    method: "POST",
  });
}

export function evaluateJobForProfile(jobId: string, profileId: string): Promise<Evaluation> {
  return request<Evaluation>(`/jobs/${jobId}/evaluate/${profileId}`, { method: "POST" });
}

export function tailorResumeForEvaluation(
  evaluationId: string,
): Promise<{ evaluation: Evaluation; resume: ResumeVersion }> {
  return request<{ evaluation: Evaluation; resume: ResumeVersion }>(
    `/evaluations/${evaluationId}/tailor-resume`,
    { method: "POST" },
  );
}

export function listDiscoverySources(activeOnly = false): Promise<DiscoverySource[]> {
  const query = activeOnly ? "?active_only=true" : "";
  return request<DiscoverySource[]>(`/discovery/sources${query}`);
}

export function createDiscoverySource(payload: {
  source_type: DiscoverySourceType;
  name: string;
  identifier: string;
  config_json?: Record<string, unknown> | null;
  is_active?: boolean;
}): Promise<DiscoverySource> {
  return request<DiscoverySource>("/discovery/sources", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function updateDiscoverySource(
  sourceId: string,
  payload: Partial<{
    name: string;
    identifier: string;
    config_json: Record<string, unknown> | null;
    is_active: boolean;
  }>,
): Promise<DiscoverySource> {
  return request<DiscoverySource>(`/discovery/sources/${sourceId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function deleteDiscoverySource(sourceId: string): Promise<void> {
  return request<void>(`/discovery/sources/${sourceId}`, { method: "DELETE" });
}

export function getProfileSearchConfig(profileId: string): Promise<ProfileSearchConfig> {
  return request<ProfileSearchConfig>(`/profiles/${profileId}/search-config`);
}

export function updateProfileSearchConfig(
  profileId: string,
  payload: Partial<{
    keywords: string[];
    locations: string[];
    work_modes: string[];
    min_match_score: number;
    interval_minutes: number;
  }>,
): Promise<ProfileSearchConfig> {
  return request<ProfileSearchConfig>(`/profiles/${profileId}/search-config`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function startProfileScheduler(profileId: string): Promise<ProfileSearchConfig> {
  return request<ProfileSearchConfig>(`/profiles/${profileId}/scheduler/start`, { method: "POST" });
}

export function pauseProfileScheduler(profileId: string): Promise<ProfileSearchConfig> {
  return request<ProfileSearchConfig>(`/profiles/${profileId}/scheduler/pause`, { method: "POST" });
}

export function resumeProfileScheduler(profileId: string): Promise<ProfileSearchConfig> {
  return request<ProfileSearchConfig>(`/profiles/${profileId}/scheduler/resume`, { method: "POST" });
}

export function stopProfileScheduler(profileId: string): Promise<ProfileSearchConfig> {
  return request<ProfileSearchConfig>(`/profiles/${profileId}/scheduler/stop`, { method: "POST" });
}

export function runDiscoveryNow(profileId: string): Promise<DiscoveryRunLog> {
  return request<DiscoveryRunLog>(`/profiles/${profileId}/discovery/run-now`, { method: "POST" });
}

export function listDiscoveryLogs(profileId: string, limit = 50): Promise<DiscoveryRunLog[]> {
  return request<DiscoveryRunLog[]>(`/profiles/${profileId}/discovery/logs?limit=${limit}`);
}

export type GmailStatus = {
  connected: boolean;
  email: string | null;
  scopes: string[];
  expiry: string | null;
  keyring_service: string;
};

export type GmailConnectResponse = {
  authorization_url: string;
  redirect_uri: string;
  scopes: string[];
  state: string;
};

export function getGmailStatus(profileId: string): Promise<GmailStatus> {
  return request<GmailStatus>(`/profiles/${profileId}/gmail/status`);
}

export function connectGmail(profileId: string): Promise<GmailConnectResponse> {
  return request<GmailConnectResponse>(`/profiles/${profileId}/gmail/connect`);
}

export function disconnectGmail(profileId: string): Promise<GmailStatus> {
  return request<GmailStatus>(`/profiles/${profileId}/gmail/disconnect`, { method: "DELETE" });
}
