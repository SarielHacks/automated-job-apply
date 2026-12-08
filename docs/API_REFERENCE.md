# API Reference (`/api/v1`)

Base URL (local): `http://127.0.0.1:8000/api/v1`  
Interactive docs: `http://127.0.0.1:8000/docs`

Error payloads use clean JSON: `{ "detail": "...", "error_code": "..." }` (no client-facing tracebacks).

## Health

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health` | Liveness |
| GET | `/health/database` | SQLite connectivity + `foreign_keys` / `journal_mode` |

## Dashboard

| Method | Path | Description |
|--------|------|-------------|
| GET | `/dashboard/stats` | Live counts: `active_profiles`, `canonical_jobs`, `evaluations`, `pending_imports`, `unreviewed_imports`, `reviewed_imports`, `confirmed_imports`, **`high_priority_opportunities`**, **`active_discovery_schedules`**, **`jobs_discovered_today`**. Optional `?profile_id=` scopes evaluations / high-priority counts. |

## Profiles

| Method | Path | Description |
|--------|------|-------------|
| POST | `/profiles` | Create candidate profile |
| GET | `/profiles` | List active profiles |
| GET | `/profiles/{profile_id}` | Get profile |
| PATCH | `/profiles/{profile_id}` | Update profile |
| DELETE | `/profiles/{profile_id}` | Soft-deactivate (`is_active=false`) |

## Resumes

| Method | Path | Description |
|--------|------|-------------|
| POST | `/profiles/{profile_id}/resumes` | Upload PDF/DOCX (multipart `file`) |
| GET | `/profiles/{profile_id}/resumes` | List versions for profile |
| GET | `/resumes/{resume_id}` | Get version |
| POST | `/resumes/{resume_id}/parse` | Parse into structured JSON |
| PATCH | `/resumes/{resume_id}/structured` | Update structured data (originals stay immutable on disk) |
| POST | `/resumes/{resume_id}/score` | ATS score (8 categories) |
| POST | `/resumes/{resume_id}/optimize` | Create optimized version + PDF |
| GET | `/resumes/{resume_id}/download` | Download generated/original file |

## Imports

| Method | Path | Description |
|--------|------|-------------|
| POST | `/imports` | Create import (`source_type`: `image` \| `text` \| `url` \| `clipboard`) |
| GET | `/imports` | List imports |
| GET | `/imports/{import_id}` | Get import |
| POST | `/imports/{import_id}/files` | Attach screenshot image(s) |
| POST | `/imports/{import_id}/text` | Attach pasted text |
| POST | `/imports/{import_id}/url` | Attach URL (SSRF-validated later on extract) |
| POST | `/imports/{import_id}/extract` | Gemini image extraction |
| POST | `/imports/{import_id}/extract-text` | Gemini text extraction |
| POST | `/imports/{import_id}/extract-url` | Connector / Playwright / Gemini URL extraction |
| PATCH | `/imports/{import_id}/review` | Save user corrections + selected profile |
| POST | `/imports/{import_id}/confirm` | Create/link `JobPosting` + `ProfileJobEvaluation` (`force_create_new`, `use_existing_job_id`, `profile_id`) |
| DELETE | `/imports/{import_id}` | Abandon import (no empty job created) |

## Jobs & evaluations

| Method | Path | Description |
|--------|------|-------------|
| GET | `/jobs` | List canonical jobs (includes `applicant_count`, `applicant_count_is_estimate`) |
| GET | `/jobs/{job_id}` | Get job |
| GET | `/jobs/{job_id}/evaluations` | Evaluations for a job (sorted by `priority_score` desc) |
| POST | `/jobs/{job_id}/evaluate/{profile_id}` | Create or refresh evaluation (match + priority) |
| GET | `/evaluations/{evaluation_id}` | Get evaluation |
| GET | `/profiles/{profile_id}/evaluations` | Profile evaluations sorted by `priority_score` desc; optional `?priority_tier=` |
| POST | `/profiles/{profile_id}/evaluations/recalculate-priorities` | Refresh freshness/competition/location priority fields |
| POST | `/evaluations/{evaluation_id}/tailor-resume` | Job-specific resume (zero fabrication) |

Evaluation payloads include `priority_score`, `priority_tier`, `priority_breakdown`, and joined `applicant_count` / `applicant_count_is_estimate`.

## Discovery sources

| Method | Path | Description |
|--------|------|-------------|
| GET | `/discovery/sources` | List sources (`?active_only=true` optional) |
| POST | `/discovery/sources` | Create source (`source_type`, `name`, `identifier`, `config_json`, `is_active`) |
| PATCH | `/discovery/sources/{source_id}` | Update name / identifier / config / active flag |
| DELETE | `/discovery/sources/{source_id}` | Delete source |

`source_type` values: `greenhouse_board`, `lever_board`, `ashby_board`, `portal_feed`, `gmail_alerts`.

## Search config & scheduler

| Method | Path | Description |
|--------|------|-------------|
| GET | `/profiles/{profile_id}/search-config` | Get or auto-create `ProfileSearchConfig` |
| PUT | `/profiles/{profile_id}/search-config` | Update keywords, locations, work_modes, `min_match_score`, `interval_minutes` |
| POST | `/profiles/{profile_id}/scheduler/start` | Enable schedule (`is_enabled=true`, set `next_run_at`) |
| POST | `/profiles/{profile_id}/scheduler/pause` | Pause (`is_paused=true`, clear `next_run_at`) |
| POST | `/profiles/{profile_id}/scheduler/resume` | Resume paused schedule |
| POST | `/profiles/{profile_id}/scheduler/stop` | Disable schedule and remove APScheduler job |
| POST | `/profiles/{profile_id}/discovery/run-now` | Manual orchestrator run → `DiscoveryRunLog` |
| GET | `/profiles/{profile_id}/discovery/logs` | Recent run logs (`?limit=1..200`) |

## Gmail OAuth (per profile)

| Method | Path | Description |
|--------|------|-------------|
| GET | `/profiles/{profile_id}/gmail/connect` | Build Google OAuth URL (`gmail.readonly`) with signed `state` |
| GET | `/profiles/{profile_id}/gmail/callback` | Exchange code, store tokens in OS keyring, return status |
| GET | `/profiles/{profile_id}/gmail/status` | Connection status (`connected`, `email`, `scopes`, `expiry`) |
| DELETE | `/profiles/{profile_id}/gmail/disconnect` | Delete keyring token for profile |

Tokens live under keyring service `job-assistant-gmail-{profile_id}` — never in SQLite or `.env`.

## Settings

| Method | Path | Description |
|--------|------|-------------|
| GET | `/settings/gemini-status` | Whether a keyring key is configured |
| POST | `/settings/gemini-key` | Store Gemini API key in OS keyring |
| DELETE | `/settings/gemini-key` | Remove keyring key |

## Confirm response shapes

Successful confirm:

```json
{
  "confirmed": true,
  "job": { "id": "...", "company_name": "...", "job_title": "..." },
  "evaluation": {
    "id": "...",
    "profile_id": "...",
    "job_id": "...",
    "match_score": 80.0,
    "priority_score": 72.5,
    "priority_tier": "high"
  }
}
```

Duplicate warning (caller may re-confirm with `use_existing_job_id` or `force_create_new`):

```json
{
  "confirmed": false,
  "duplicate_detected": true,
  "existing_job": { "id": "...", "company_name": "...", "job_title": "..." },
  "existing_evaluation": { "id": "..." },
  "existing_application": { "id": "..." }
}
```
