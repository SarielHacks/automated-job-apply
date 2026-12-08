# Database Design (Phase 1)

SQLite database at `data/database/application.db` (override with `DATABASE_PATH`).  
Engine pragmas on every connection: `PRAGMA foreign_keys=ON`, `PRAGMA journal_mode=WAL`.  
Alembic uses `render_as_batch=True`. Current head: `a65ca5691dc4`.

## Entity-relationship diagram

```mermaid
erDiagram
    CANDIDATE_PROFILES ||--o{ RESUME_VERSIONS : owns
    CANDIDATE_PROFILES ||--o{ PROFILE_JOB_EVALUATIONS : evaluates
    JOB_POSTINGS ||--o{ PROFILE_JOB_EVALUATIONS : scored_by
    JOB_POSTINGS ||--o{ JOB_IMPORTS : confirmed_from
    JOB_POSTINGS ||--o{ RESUME_VERSIONS : tailored_for
    PROFILE_JOB_EVALUATIONS ||--o{ APPLICATIONS : tracks
    RESUME_VERSIONS ||--o{ APPLICATIONS : attached_to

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
```

## Integrity rules

| Rule | Enforcement |
|------|-------------|
| `JobImport.job_id` nullable until confirm | Column nullable; services leave it `NULL` until `confirm_import` |
| One evaluation per `(profile_id, job_id)` | `UNIQUE(profile_id, job_id)` on `profile_job_evaluations` |
| Resume ownership | `ResumeVersion.profile_id` FK; application attach rejects cross-profile resumes |
| Application requires evaluation | `applications.evaluation_id` FK + tests |
| Foreign keys | `PRAGMA foreign_keys=ON` + FK columns |

## File artifacts (outside SQLite)

- `data/profiles/{profile_id}/resumes/{original\|optimized\|job_specific}/` — short UUID filenames
- `data/imports/{import_id}/` — original screenshots, derivatives, extraction audit JSON
- `data/logs/application.log` — rotating structured logs (not schema)

## Notes

- Canonical jobs are global; evaluations and resumes are profile-scoped.
- Re-importing the same posting reuses `JobPosting` via URL/content duplicate detection and creates at most one `ProfileJobEvaluation` per profile.
