# Database Design (Phase 1 + Phase 2)

SQLite database at `data/database/application.db` (override with `DATABASE_PATH`).  
Engine pragmas on every connection: `PRAGMA foreign_keys=ON`, `PRAGMA journal_mode=WAL`.  
Alembic uses `render_as_batch=True`. Current head: `c2d4f8a91b03`.

## Entity-relationship diagram

```mermaid
erDiagram
    CANDIDATE_PROFILES ||--o{ RESUME_VERSIONS : owns
    CANDIDATE_PROFILES ||--o{ PROFILE_JOB_EVALUATIONS : evaluates
    CANDIDATE_PROFILES ||--o| PROFILE_SEARCH_CONFIGS : schedules
    CANDIDATE_PROFILES ||--o{ DISCOVERY_RUN_LOGS : runs
    JOB_POSTINGS ||--o{ PROFILE_JOB_EVALUATIONS : scored_by
    JOB_POSTINGS ||--o{ JOB_IMPORTS : confirmed_from
    JOB_POSTINGS ||--o{ RESUME_VERSIONS : tailored_for
    PROFILE_JOB_EVALUATIONS ||--o{ APPLICATIONS : tracks
    RESUME_VERSIONS ||--o{ APPLICATIONS : attached_to
    DISCOVERY_SOURCES ||--o{ DISCOVERY_RUN_LOGS : optionally_scoped

    CANDIDATE_PROFILES {
        string id PK
        string name
        string profile_name
        json target_roles
        json core_skills
        int experience_min
        int experience_max
        string education
        json location_preferences
        bool is_active
        datetime created_at
        datetime updated_at
    }

    RESUME_VERSIONS {
        string id PK
        string profile_id FK
        string version_type
        string file_path
        json structured_data
        float ats_score
        string source_job_id FK
        int version_number
        bool is_original
        datetime created_at
    }

    JOB_POSTINGS {
        string id PK
        string source_job_id
        string canonical_url
        string company_name
        string job_title
        string location
        string experience_required
        json required_skills
        json preferred_skills
        string education
        string salary_range
        string employment_type
        text job_description
        string recruiter_email
        string posting_date
        int applicant_count
        bool applicant_count_is_estimate
        string content_hash
        datetime first_discovered_at
        datetime last_updated_at
        datetime created_at
    }

    JOB_IMPORTS {
        string id PK
        string job_id FK "NULL until confirm"
        string source_type
        text source_url
        text original_files_path
        json extraction_result
        string extraction_status
        string review_status
        json profile_recommendation
        datetime created_at
        datetime confirmed_at
    }

    PROFILE_JOB_EVALUATIONS {
        string id PK
        string profile_id FK
        string job_id FK
        float match_score
        text match_reason
        json matched_skills
        json missing_skills
        string eligibility_status
        float priority_score
        string priority_tier
        json priority_breakdown
        string evaluation_status
        datetime created_at
        datetime updated_at
    }

    APPLICATIONS {
        string id PK
        string evaluation_id FK
        string resume_version_id FK
        string application_status
        string application_method
        datetime submitted_at
        string confirmation_reference
        string verification_status
        datetime created_at
        datetime updated_at
    }

    DISCOVERY_SOURCES {
        string id PK
        string source_type
        string name
        string identifier
        json config_json
        bool is_active
        datetime created_at
        datetime updated_at
    }

    PROFILE_SEARCH_CONFIGS {
        string id PK
        string profile_id FK
        json keywords
        json locations
        json work_modes
        float min_match_score
        int interval_minutes
        bool is_enabled
        bool is_paused
        datetime last_run_at
        datetime next_run_at
        datetime created_at
        datetime updated_at
    }

    DISCOVERY_RUN_LOGS {
        string id PK
        string profile_id FK
        string source_id FK
        string trigger_type
        string status
        int jobs_fetched
        int jobs_new
        int jobs_duplicate
        text error_message
        datetime started_at
        datetime finished_at
    }
```

## Phase 2 tables

| Table | Purpose |
|-------|---------|
| `discovery_sources` | Global ATS/portal/Gmail source catalog (`greenhouse_board`, `lever_board`, `ashby_board`, `portal_feed`, `gmail_alerts`) |
| `profile_search_configs` | Per-profile keywords, locations, work modes, `min_match_score`, interval, enable/pause, last/next run |
| `discovery_run_logs` | Manual/scheduled run audit (`completed`, `partial_error`, `failed`) with fetch/new/duplicate counts |

## Priority / competition columns (Milestone 2D)

| Table | Columns |
|-------|---------|
| `job_postings` | `applicant_count` (nullable), `applicant_count_is_estimate` (default `True` — portal estimates never solely decide priority) |
| `profile_job_evaluations` | `priority_score`, `priority_tier` (`very_high`/`high`/`medium`/`lower`), `priority_breakdown` (JSON weights + factor scores + explanation) |

## Integrity rules

| Rule | Enforcement |
|------|-------------|
| `JobImport.job_id` nullable until confirm | Column nullable; services leave it `NULL` until `confirm_import` |
| One evaluation per `(profile_id, job_id)` | `UNIQUE(profile_id, job_id)` on `profile_job_evaluations` |
| One search config per profile | Unique `profile_id` on `profile_search_configs` |
| Resume ownership | `ResumeVersion.profile_id` FK; application attach rejects cross-profile resumes |
| Application requires evaluation | `applications.evaluation_id` FK + tests |
| Foreign keys | `PRAGMA foreign_keys=ON` + FK columns |
| Gmail OAuth tokens | **Not** stored in SQLite — OS keyring only (`job-assistant-gmail-{profile_id}`) |

## File artifacts (outside SQLite)

- `data/profiles/{profile_id}/resumes/{original\|optimized\|job_specific}/` — short UUID filenames
- `data/imports/{import_id}/` — original screenshots, derivatives, extraction audit JSON
- `data/logs/application.log` — rotating structured logs (not schema)
- `data/database/scheduler.db` — optional APScheduler SQLAlchemy jobstore (when not using memory store)

## Notes

- Canonical jobs are global; evaluations, search configs, Gmail connections, and resumes are profile-scoped.
- Automated discovery (ATS / portal / Gmail) reuses the same `JobPosting` + `duplicate_service` + `ProfileJobEvaluation` pipeline as manual imports.
- Re-importing or re-discovering the same posting reuses `JobPosting` and creates at most one `ProfileJobEvaluation` per profile.
