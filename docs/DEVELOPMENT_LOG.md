# Development Log — Phase 1 (Milestones 1A–1G)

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

## Known Phase 1 boundaries

- Application tracking UI is deferred; ownership enforcement exists in `application_service`.
- Live Gemini calls are optional and gated behind `@pytest.mark.live`.
- Spec Section 18 is not numbered in `IMPLEMENTATION_SPEC.md`; Phase 1 acceptance maps to Sections 11–13 (suite in §12, execution rules in §13).
