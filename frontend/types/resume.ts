export type Profile = {
  id: string;
  name: string;
  profile_name: string;
  target_roles: string[];
  core_skills: string[];
  experience_min: number | null;
  experience_max: number | null;
  education: string | null;
  location_preferences: string[];
  created_at: string;
  updated_at: string;
  is_active: boolean;
};

export type StructuredResumeData = {
  basics: {
    name: string | null;
    email: string | null;
    phone: string | null;
    location: string | null;
    summary: string | null;
    links: string[];
  };
  skills: Array<{ category: string | null; keywords: string[] }>;
  work: Array<{
    company: string | null;
    position: string | null;
    start_date: string | null;
    end_date: string | null;
    highlights: string[];
  }>;
  projects: Array<{
    name: string | null;
    description: string | null;
    technologies: string[];
    highlights: string[];
  }>;
  education: Array<{
    institution: string | null;
    degree: string | null;
    field_of_study: string | null;
    start_date: string | null;
    end_date: string | null;
  }>;
  certifications: Array<{
    name: string | null;
    issuer: string | null;
    date: string | null;
  }>;
  achievements: string[];
  parsing_warnings: string[];
};

export type ResumeVersion = {
  id: string;
  profile_id: string;
  version_type: string;
  file_path: string;
  structured_data: StructuredResumeData;
  ats_score: number | null;
  source_job_id: string | null;
  version_number: number;
  created_at: string;
  is_original: boolean;
};

export type AtsCategoryBreakdown = {
  category: string;
  score: number;
  max_score: number;
  findings: string[];
  recommendations: string[];
};

export type AtsScoreResult = {
  resume_id: string;
  profile_id: string;
  ats_score: number;
  target_score: number;
  meets_target: boolean;
  categories: AtsCategoryBreakdown[];
  disclaimer: string;
  resume: ResumeVersion;
};

export type OptimizeResumeResult = {
  source_resume_id: string;
  optimized_resume: ResumeVersion;
  ats_score: number | null;
  changes_summary: string[];
  disclaimer: string;
};
