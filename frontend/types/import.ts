export type ImportSourceType = "image" | "url" | "text";

export type ImportArtifact = {
  index: number;
  short_id: string;
  kind: string;
  content_type: string;
  original_filename: string;
  original_relpath: string;
  processed_filename: string;
  processed_relpath: string;
  original_bytes: number;
  processed_bytes: number;
  source_hint: string | null;
};

export type FieldEvidence = {
  field_name: string;
  source_quote: string;
};

export type ProfileMatch = {
  recommended_profile_id: string | null;
  match_score: number;
  match_reason: string;
  validation_rejected?: boolean;
};

export type JobExtraction = {
  job_title: string | null;
  company_name: string | null;
  location: string | null;
  experience_required: string | null;
  required_skills: string[];
  preferred_skills: string[];
  education: string | null;
  salary_range: string | null;
  employment_type: string | null;
  job_description: string | null;
  recruiter_email: string | null;
  application_url: string | null;
  posting_date: string | null;
  extraction_confidence: number;
  conflicts_detected: string[];
  fields_requiring_review: string[];
  field_evidence: FieldEvidence[];
  profile_match: ProfileMatch | null;
};

export type JobImportReviewUpdate = {
  job_title: string | null;
  company_name: string | null;
  location: string | null;
  experience_required: string | null;
  required_skills: string[];
  preferred_skills: string[];
  education: string | null;
  salary_range: string | null;
  employment_type: string | null;
  job_description: string | null;
  recruiter_email: string | null;
  application_url: string | null;
  posting_date: string | null;
  selected_profile_id: string | null;
};

export type JobImport = {
  id: string;
  job_id: string | null;
  source_type: string;
  source_url: string | null;
  original_files_path: string | null;
  extraction_result: JobExtraction | Record<string, unknown> | null;
  extraction_status: string;
  review_status: string;
  profile_recommendation: ProfileMatch | Record<string, unknown> | null;
  created_at: string;
  confirmed_at: string | null;
  source_text: string | null;
  artifacts: ImportArtifact[];
  image_count: number;
  processed_total_bytes: number;
  user_corrections: JobImportReviewUpdate | Record<string, unknown> | null;
  extraction_error: string | null;
};

export type GeminiStatus = {
  configured: boolean;
  masked_key: string | null;
  model_id: string;
  keyring_service: string;
};
