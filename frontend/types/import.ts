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

export type JobImport = {
  id: string;
  job_id: string | null;
  source_type: string;
  source_url: string | null;
  original_files_path: string | null;
  extraction_result: Record<string, unknown> | null;
  extraction_status: string;
  review_status: string;
  profile_recommendation: Record<string, unknown> | null;
  created_at: string;
  confirmed_at: string | null;
  source_text: string | null;
  artifacts: ImportArtifact[];
  image_count: number;
  processed_total_bytes: number;
};
