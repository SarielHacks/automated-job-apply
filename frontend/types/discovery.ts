export type DiscoverySourceType =
  | "greenhouse_board"
  | "lever_board"
  | "ashby_board"
  | "portal_feed"
  | "gmail_alerts";

export type DiscoverySource = {
  id: string;
  source_type: DiscoverySourceType | string;
  name: string;
  identifier: string;
  config_json: Record<string, unknown> | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
};

export type ProfileSearchConfig = {
  id: string;
  profile_id: string;
  keywords: string[];
  locations: string[];
  work_modes: string[];
  min_match_score: number;
  interval_minutes: number;
  is_enabled: boolean;
  is_paused: boolean;
  last_run_at: string | null;
  next_run_at: string | null;
  created_at: string;
  updated_at: string;
};

export type DiscoveryRunLog = {
  id: string;
  profile_id: string;
  source_id: string | null;
  trigger_type: string;
  status: string;
  jobs_fetched: number;
  jobs_new: number;
  jobs_duplicate: number;
  error_message: string | null;
  started_at: string;
  finished_at: string | null;
};
