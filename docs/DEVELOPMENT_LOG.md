# Development Log — Phase 1 (1A–1G) & Phase 2 (2A–2E)

## Milestone 1A — Project Foundation & Database

- Scaffolded FastAPI backend, Next.js frontend, SQLite + SQLAlchemy models, Alembic initial migration (`a65ca5691dc4`, `render_as_batch=True`).
- Health endpoints, Candidate Profile CRUD, FK/WAL pragmas, constraint tests.
- Commit message pattern: `1A: ...`

## Milestone 1B — Resume Parsing & Structured Storage

- PDF/DOCX upload with magic-byte validation, text extraction, structured JSON persistence.
- Profile-scoped resume ownership and listing isolation.
- Short UUID filenames + Windows long-path (`\\?\`) writes for OneDrive `MAX_PATH`.

## Milestone 1C — ATS Scoring & PDF Generation

- Explainable 8-category ATS scorer.
- General resume optimisation creating a new `ResumeVersion`.
- Jinja2 single-column HTML template + Playwright `page.pdf()` selectable-text export.

## Milestone 1D — Manual Job Import Foundation

- Add Job modal: multi-image drag/drop, file picker, clipboard paste, URL, text.
- Local `data/imports/{id}/` artifact storage and `JobImport` tracking with nullable `job_id`.
- Abandoned imports never create empty `JobPosting` rows.

## Milestone 1E — Gemini Extraction & Review

- `google-genai` client with OS keyring secret storage (no `.env` keys).
- `JobExtraction` schema with `FieldEvidence`, conflict detection, profile recommendation validation.
- Editable review UI; extraction never creates canonical jobs.

## Milestone 1F — Canonical Jobs & Deduplication

- URL canonicalisation, ATS connectors (Greenhouse/Lever/Ashby) + Playwright SSRF-safe fallback.
- RapidFuzz duplicate detection; confirm flow with `force_create_new` / `use_existing_job_id`.
- `ProfileJobEvaluation` creation with `UNIQUE(profile_id, job_id)`; job-specific resume tailoring.

## Milestone 1G — Integration & Reliability

- Structured rotating logging to `data/logs/application.log` with secret/PII redaction.
- Global FastAPI exception handlers returning `{detail, error_code}` without client tracebacks.
- Dashboard live metrics (`/dashboard/stats`) + quick actions (Add Job, Manage Profiles, Tailor Resumes).
- Acceptance suite completion: cross-profile resume attach enforcement, Section 12.8 dual-profile E2E + engine restart persistence.
- Documentation: `README.md`, `docs/DATABASE_DESIGN.md`, `docs/API_REFERENCE.md`, this log.
- Hygiene: `.gitignore` covers `.env`, SQLite, `data/profiles|imports|logs`, `.venv`, `node_modules`; Alembic at head.

## Milestone 2A — Discovery Models, Search Configs & APScheduler

- Tables: `discovery_sources`, `profile_search_configs`, `discovery_run_logs` (Alembic `531680d5ceba`).
- CRUD APIs for sources + per-profile search config; Start/Pause/Resume/Stop/Run-Now scheduler service.

## Milestone 2B — ATS Board & Portal Discovery Orchestrator

- Greenhouse / Lever / Ashby board listing + public portal feed connector (SSRF-safe).
- Orchestrator: fetch → filter → dedupe → `JobPosting` / `JobImport` audit → evaluate.

## Milestone 2C — Gmail Job Alert Ingestion

- Per-profile Google OAuth 2.0 (`gmail.readonly`); tokens in OS keyring `job-assistant-gmail-{profile_id}`.
- Alert MIME parsing; public ATS links via connectors; LinkedIn/Naukri via Gemini from email (no login scraping).

## Milestone 2D — Competition Analysis & Combined Priority Engine

- Alembic `c2d4f8a91b03`: `applicant_count` / `applicant_count_is_estimate` on jobs; `priority_tier` / `priority_breakdown` on evaluations.
- Weighted priority: match 45% · competition 25% · freshness 15% · location 10% · experience 5%.
- Recalculate-priorities API + Jobs UI badges/breakdown.

## Milestone 2E — Automation Control Center UI & Phase 2 E2E

- `/discovery` Control Center: scheduler status badges, chip editors, sources manager with Gmail status, filterable run history.
- Dashboard telemetry: high/very-high priority count, active schedules, jobs discovered today.
- Mocked Phase 2 dual-profile E2E acceptance (`test_phase2_e2e.py`).
- Docs refreshed for Phase 2 schema, APIs, and Gmail/ATS setup.

## Known boundaries

- Application tracking UI remains deferred; ownership enforcement exists in `application_service`.
- Live Gemini / live Gmail calls are optional; default pytest suite is fully mocked.
- Phase 3+ Playwright application automation is out of scope for Phase 2.
