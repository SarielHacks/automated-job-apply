Markdown
# Cursor Implementation Specification
**AI-Powered Job Search, Resume Intelligence & Application Automation Platform**

* **Document Version:** 1.0
* **Product Baseline:** SRS v2.1
* **Implementation Scope:** Milestones 1A–1G
* **Architecture:** Local-first, modular, human-supervised
* **Primary AI Provider:** Google Gemini (`google-genai`)
* **Primary Development Environment:** Cursor
* **Secondary Development Environment:** Google Antigravity (optional)

---

## 1. Purpose
This document defines the engineering implementation requirements for Milestones 1A–1G.
Cursor must use this document as the implementation reference when scaffolding, developing, testing, and modifying the application.

The system must support:
1. Multiple independent candidate profiles.
2. Resume upload, parsing, structured storage, and PDF generation.
3. Explainable ATS compatibility scoring.
4. Job imports through images, screenshots, clipboard paste, URLs, and pasted text.
5. Gemini-powered job extraction using structured outputs.
6. Duplicate detection and canonical job management.
7. Profile-specific job evaluations and resume versions.

The implementation must remain modular so that automated job discovery, Gmail integration, and application automation can be introduced later without redesigning the foundation.

---

## 2. Technology Stack

| Component | Technology |
| :--- | :--- |
| Frontend | Next.js / React |
| UI | Tailwind CSS + shadcn/ui |
| Backend | Python + FastAPI |
| Database | SQLite |
| ORM | SQLAlchemy 2.x |
| Migrations | Alembic (`render_as_batch=True`) |
| Data validation | Pydantic v2 |
| AI integration | `google-genai` |
| AI output validation | Gemini Structured Outputs + Pydantic |
| Resume parsing | PyMuPDF + python-docx |
| Resume rendering | Jinja2 + HTML/CSS + Playwright PDF |
| Browser automation | Playwright |
| Fuzzy matching | RapidFuzz |
| Credential storage | OS Keyring (`keyring`) |
| Scheduling (future) | APScheduler |
| Backend testing | `pytest` + `pytest-asyncio` + `HTTPX` |
| Frontend testing | Vitest + React Testing Library |
| Version control | Git |

Use Python 3.12 or another compatible, supported Python version. Pin dependencies in `pyproject.toml` and maintain a reproducible lockfile.
Gemini model identifiers must be configurable. Do not hardcode model names throughout the application.

---

## 3. Repository Directory Structure

```text
job-assistant/
│
├── frontend/
│   ├── app/
│   │   ├── dashboard/
│   │   ├── profiles/
│   │   ├── resumes/
│   │   ├── jobs/
│   │   ├── imports/
│   │   └── settings/
│   │
│   ├── components/
│   │   ├── layout/
│   │   ├── profiles/
│   │   ├── resumes/
│   │   ├── jobs/
│   │   └── imports/
│   │
│   ├── lib/
│   ├── hooks/
│   ├── types/
│   ├── tests/
│   ├── package.json
│   └── ...
│
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── config.py
│   │   ├── database.py
│   │   │
│   │   ├── api/
│   │   │   ├── router.py
│   │   │   └── routes/
│   │   │       ├── health.py
│   │   │       ├── profiles.py
│   │   │       ├── resumes.py
│   │   │       ├── jobs.py
│   │   │       ├── imports.py
│   │   │       └── evaluations.py
│   │   │
│   │   ├── models/
│   │   │   ├── base.py
│   │   │   ├── profile.py
│   │   │   ├── resume.py
│   │   │   ├── job.py
│   │   │   ├── job_import.py
│   │   │   ├── evaluation.py
│   │   │   └── application.py
│   │   │
│   │   ├── schemas/
│   │   │   ├── profile.py
│   │   │   ├── resume.py
│   │   │   ├── job.py
│   │   │   ├── job_import.py
│   │   │   ├── evaluation.py
│   │   │   └── ai_extraction.py
│   │   │
│   │   ├── services/
│   │   │   ├── profile_service.py
│   │   │   ├── resume_service.py
│   │   │   ├── ats_service.py
│   │   │   ├── pdf_service.py
│   │   │   ├── job_service.py
│   │   │   ├── import_service.py
│   │   │   ├── duplicate_service.py
│   │   │   └── evaluation_service.py
│   │   │
│   │   ├── ai/
│   │   │   ├── gemini_client.py
│   │   │   ├── prompts/
│   │   │   │   ├── job_extraction.py
│   │   │   │   ├── resume_parsing.py
│   │   │   │   └── resume_tailoring.py
│   │   │   └── schemas/
│   │   │       └── job_extraction.py
│   │   │
│   │   ├── connectors/
│   │   │   ├── base.py
│   │   │   ├── greenhouse.py
│   │   │   ├── lever.py
│   │   │   └── ashby.py
│   │   │
│   │   ├── utils/
│   │   │   ├── file_validation.py
│   │   │   ├── url_security.py
│   │   │   ├── text_normalization.py
│   │   │   └── hashing.py
│   │   │
│   │   └── tests/
│   │       ├── conftest.py
│   │       ├── unit/
│   │       ├── integration/
│   │       └── acceptance/
│   │
│   ├── alembic/
│   ├── alembic.ini
│   ├── pyproject.toml
│   └── ...
│
├── data/
│   ├── database/
│   │   └── application.db
│   │
│   ├── profiles/
│   │   └── {profile_id}/
│   │       ├── resumes/
│   │       │   ├── original/
│   │       │   ├── optimized/
│   │       │   └── job_specific/
│   │       │
│   │       ├── browser_state/
│   │       ├── email/
│   │       └── logs/
│   │
│   ├── imports/
│   │   └── {import_id}/
│   │       ├── originals/
│   │       ├── processed/
│   │       └── extraction.json
│   │
│   ├── templates/
│   │   └── resume/
│   │
│   └── logs/
│
├── docs/
│   ├── SRS.md
│   ├── IMPLEMENTATION_SPEC.md
│   ├── DATABASE_DESIGN.md
│   ├── API_REFERENCE.md
│   └── DEVELOPMENT_LOG.md
│
├── .cursorrules
├── .gitignore
├── README.md
└── ...
4. Database Design
4.1 Database Principles
Use one local SQLite database shared by the application (./data/database/application.db).
Candidate-specific information must be associated with a CandidateProfile through explicit foreign-key relationships.
Global job information must not be duplicated simply because multiple candidate profiles are interested in the same vacancy.

Plaintext
CandidateProfile ──(1:N)──> ProfileJobEvaluation <──(N:1)── JobPosting <──(1:N)── JobImport
                                   │
                                 (1:N)
                                   v
                              Application

CandidateProfile ──(1:N)──> ResumeVersion
4.2 Database Entities
CandidateProfile
id: UUID primary key

name: Candidate full name

profile_name: Display name

target_roles: JSON array of target job roles

core_skills: JSON array of skills

experience_min: Minimum experience in years (nullable)

experience_max: Maximum experience in years (nullable)

education: Optional education summary

location_preferences: JSON array

created_at: DateTime

updated_at: DateTime

is_active: Boolean (default True)

ResumeVersion
id: UUID primary key

profile_id: Foreign key to CandidateProfile.id

version_type: original, optimized, or job_specific

file_path: Local PDF/DOCX path

structured_data: JSON resume representation

ats_score: Nullable numeric score

source_job_id: Optional foreign key to JobPosting.id

version_number: Integer

created_at: DateTime

is_original: Boolean

JobPosting
id: UUID primary key

source_job_id: Nullable external job ID

canonical_url: Nullable canonical URL

company_name: String

job_title: String

location: Nullable string

experience_required: Nullable string

required_skills: JSON array

preferred_skills: JSON array

education: Nullable string

salary_range: Nullable string

employment_type: Nullable string

job_description: Nullable text

recruiter_email: Nullable string

posting_date: Nullable string

first_discovered_at: DateTime

last_updated_at: DateTime

content_hash: String

created_at: DateTime

JobImport
id: UUID primary key

job_id: Nullable foreign key to JobPosting.id

source_type: image, url, text, email, or ats

source_url: Nullable string

original_files_path: Nullable string

extraction_result: Nullable JSON

extraction_status: String (pending, extracted, failed)

review_status: String (unreviewed, reviewed, confirmed, abandoned)

profile_recommendation: Nullable JSON

created_at: DateTime

confirmed_at: Nullable DateTime

Mandatory Rule: job_id must remain NULL until the user confirms the import. Do not create empty JobPosting rows for unconfirmed or abandoned imports.

ProfileJobEvaluation
id: UUID primary key

profile_id: Foreign key to CandidateProfile.id

job_id: Foreign key to JobPosting.id

match_score: Numeric score (0–100)

match_reason: Text

matched_skills: JSON array

missing_skills: JSON array

eligibility_status: String

priority_score: Numeric score

evaluation_status: String

created_at: DateTime

updated_at: DateTime

Mandatory Database Constraint: UNIQUE(profile_id, job_id) enforced at the SQLite schema level.

Application
id: UUID primary key

evaluation_id: Foreign key to ProfileJobEvaluation.id

resume_version_id: Nullable foreign key to ResumeVersion.id

application_status: String

application_method: String

submitted_at: Nullable DateTime

confirmation_reference: Nullable string

verification_status: String

created_at: DateTime

updated_at: DateTime

4.3 SQLAlchemy & SQLite Configuration
Ensure ./data/database directory is created automatically (Path("./data/database").mkdir(parents=True, exist_ok=True)) before engine initialization.

Enable SQLite foreign-key enforcement and WAL mode on every connection:

Python
from pathlib import Path
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

Path("./data/database").mkdir(parents=True, exist_ok=True)
DATABASE_URL = "sqlite:///./data/database/application.db"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False, "timeout": 30},
)

@event.listens_for(engine, "connect")
def set_sqlite_pragmas(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.close()

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

class Base(DeclarativeBase):
    pass
5. Alembic Migration Requirements
Configure render_as_batch=True in alembic/env.py so SQLite table alterations work across future milestones.

Use alembic revision --autogenerate -m "..." and inspect every migration file before applying (alembic upgrade head).

Test both upgrade head and downgrade -1 on a disposable database.

6. FastAPI API Specification (/api/v1)
6.1 Health
GET /api/v1/health — Application health

GET /api/v1/health/database — Database connectivity & PRAGMA check

6.2 Candidate Profiles
POST /api/v1/profiles — Create profile

GET /api/v1/profiles — List active profiles

GET /api/v1/profiles/{profile_id} — Profile details

PATCH /api/v1/profiles/{profile_id} — Update profile

DELETE /api/v1/profiles/{profile_id} — Archive profile (is_active=False)

6.3 Resume Management
POST /api/v1/profiles/{profile_id}/resumes — Upload PDF/DOCX resume

GET /api/v1/profiles/{profile_id}/resumes — List profile resume versions

GET /api/v1/resumes/{resume_id} — Resume details

POST /api/v1/resumes/{resume_id}/parse — Parse into structured JSON

POST /api/v1/resumes/{resume_id}/score — Calculate explainable ATS score

POST /api/v1/resumes/{resume_id}/optimize — Generate general optimised version

GET /api/v1/resumes/{resume_id}/download — Download PDF/DOCX file

6.4 Job Imports
POST /api/v1/imports — Initialize import record (job_id=None)

POST /api/v1/imports/{import_id}/files — Upload single/multiple images

POST /api/v1/imports/{import_id}/extract — Run multimodal Gemini extraction

POST /api/v1/imports/{import_id}/extract-url — Run 3-tier URL extraction

POST /api/v1/imports/{import_id}/extract-text — Run pasted text extraction

GET /api/v1/imports/{import_id} — Retrieve import & extraction state

PATCH /api/v1/imports/{import_id}/review — Save user corrections

POST /api/v1/imports/{import_id}/confirm — Transactional duplicate check + link/create JobPosting + create ProfileJobEvaluation

DELETE /api/v1/imports/{import_id} — Cancel or archive import

6.5 Jobs & Evaluations
GET /api/v1/jobs — List canonical jobs

GET /api/v1/jobs/{job_id} — Canonical job details

GET /api/v1/jobs/{job_id}/evaluations — Evaluations across all profiles

GET /api/v1/profiles/{profile_id}/evaluations — Profile-specific evaluations

POST /api/v1/jobs/{job_id}/evaluate/{profile_id} — Evaluate canonical job for a profile

GET /api/v1/evaluations/{evaluation_id} — Evaluation details

POST /api/v1/evaluations/{evaluation_id}/tailor-resume — Generate job-specific ResumeVersion

7. Gemini Integration (google-genai)
Import from google import genai inside backend/app/ai/gemini_client.py only.

Retrieve the API key from the OS keyring (keyring.get_password(...)).

Use Pydantic v2 Structured Outputs (response_schema=JobExtraction). Do not use free-form dict[str, str] types in Gemini schemas.

Python
from typing import Optional
from pydantic import BaseModel, Field


class FieldEvidence(BaseModel):
    field_name: str
    source_quote: str


class ProfileMatch(BaseModel):
    recommended_profile_id: Optional[str] = None
    match_score: float = Field(ge=0, le=100)
    match_reason: str


class JobExtraction(BaseModel):
    job_title: Optional[str] = None
    company_name: Optional[str] = None
    location: Optional[str] = None
    experience_required: Optional[str] = None

    required_skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)

    education: Optional[str] = None
    salary_range: Optional[str] = None
    employment_type: Optional[str] = None
    job_description: Optional[str] = None
    recruiter_email: Optional[str] = None
    application_url: Optional[str] = None
    posting_date: Optional[str] = None

    extraction_confidence: float = Field(ge=0, le=1)
    conflicts_detected: list[str] = Field(default_factory=list)
    fields_requiring_review: list[str] = Field(default_factory=list)
    field_evidence: list[FieldEvidence] = Field(default_factory=list)

    profile_match: Optional[ProfileMatch] = None
Store raw uploaded images in data/imports/{import_id}/originals/ and compressed derivatives (<20 MB total inline payload) in data/imports/{import_id}/processed/.

Validate profile_match.recommended_profile_id against active CandidateProfile rows in SQLite before presenting it as a UI suggestion.

8. URL Extraction & SSRF Security (utils/url_security.py)
SSRF Protection: Allow http/https only; resolve DNS and block 127.0.0.0/8, ::1, RFC1918 private ranges (10/8, 172.16/12, 192.168/16), link-local (169.254.0.0/16 / fe80::/10), unsafe ports, and unsafe HTTP redirects.

Tier 1 (ATS Connectors): Dedicated public API connectors for greenhouse.py, lever.py, and ashby.py.

Tier 2 (Playwright Fallback): Open page with wait_until="domcontentloaded", wait for semantic content selectors with configurable timeout (networkidle optional only), strip boilerplate tags, and pass text to Gemini.

Tier 3 (Manual Fallback): Return structured fallback status on 401/403/429 or login redirects so the frontend switches cleanly to Screenshot Upload or Paste Text.

9. Duplicate Detection (services/duplicate_service.py)
Canonical URL: Strip tracking parameters (utm_*, refId, fbclid, etc.) while preserving job-identifying query IDs.

Source ID Match: Check exact (source_type/platform, source_job_id) match.

Fuzzy Match: Normalise company suffixes (Pvt, Ltd, Inc, Technologies) and run rapidfuzz.fuzz.token_sort_ratio (>= 85.0 default threshold) on company_name + job_title, using location as supporting evidence.

Profile Evaluation Check: Reuse existing JobPosting when matched globally; create a new ProfileJobEvaluation if the profile has not evaluated it yet, or return the existing evaluation/application if it has.

10. Resume Engine (services/resume_service.py, ats_service.py, pdf_service.py)
Parse PDF (PyMuPDF) and DOCX (python-docx) into a JSON Resume-inspired schema.

Score resumes transparently across 8 weighted categories with per-category breakdown.

Tailor resumes per ProfileJobEvaluation using verified source resume facts only (zero fabrication).

Render structured resume JSON through Jinja2 HTML/CSS templates into selectable-text PDFs via Playwright page.pdf().

11. Milestone Plan (1A–1G)
Milestone 1A — Project Foundation & Database: Repo scaffolding, FastAPI app, Next.js scaffold, SQLite + SQLAlchemy models, Alembic initial migration (render_as_batch=True), health endpoints, Candidate Profile CRUD, and database constraint tests.

Milestone 1B — Resume Parsing & Structured Storage: PDF/DOCX upload & magic-byte validation, text extraction, structured JSON persistence, and resume ownership checks.

Milestone 1C — ATS Scoring & PDF Generation: Explainable ATS scorer, general resume optimisation, Jinja2 HTML/CSS single-column template, Playwright PDF export, and version history.

Milestone 1D — Manual Job Import Foundation: Add Job modal (multi-image drag-and-drop, file picker, Ctrl+V/Cmd+V clipboard paste, URL input, text input), local import artifact storage, and JobImport tracking.

Milestone 1E — Gemini Extraction & Review: gemini_client.py with google-genai, JobExtraction schema, multi-image conflict detection, field evidence, profile recommendation validation, and editable preview UI.

Milestone 1F — Canonical Jobs & Deduplication: URL canonicalisation, ATS connectors + Playwright SSRF-safe extractor, RapidFuzz duplicate detection, JobPosting reuse, and ProfileJobEvaluation creation.

Milestone 1G — Integration & Reliability: End-to-end acceptance suite (Section 12.8), restart persistence verification, cross-profile isolation checks, logging, and README setup guide.

12. Pytest Acceptance Suite
All tests in backend/app/tests/ must pass using mocked Gemini responses (keep live API tests in a separate @pytest.mark.live marker):

12.1 Database: test_job_import_allows_null_job_id, test_job_import_can_link_existing_job, test_profile_job_evaluation_unique_constraint, test_foreign_keys_are_enforced, test_application_requires_valid_evaluation, test_resume_version_belongs_to_profile.

12.2 Profile Isolation: test_two_profiles_can_be_created, test_profile_resume_listing_is_isolated, test_profile_evaluations_are_isolated, test_same_job_can_be_evaluated_by_two_profiles, test_resume_cannot_be_attached_to_another_profiles_application.

12.3 Imports: test_image_import_creates_job_import, test_multiple_images_attach_to_one_import, test_clipboard_image_payload_is_supported, test_text_import_creates_job_import, test_url_import_creates_job_import, test_import_original_files_are_preserved, test_abandoned_import_does_not_create_empty_job.

12.4 Gemini Extraction (Mocked): test_valid_extraction_matches_pydantic_schema, test_extraction_includes_field_evidence, test_extraction_conflicts_are_preserved, test_missing_fields_remain_unknown, test_invalid_profile_recommendation_is_rejected, test_invalid_gemini_response_does_not_create_job.

12.5 Duplicate Detection: test_canonical_url_duplicate_is_detected, test_tracking_parameters_are_removed, test_similar_company_names_are_normalized, test_fuzzy_job_title_match_is_detected, test_same_job_from_different_sources_is_reused, test_same_job_can_be_linked_to_second_profile, test_same_profile_duplicate_evaluation_is_prevented, test_existing_application_is_returned.

12.6 Resumes: test_pdf_resume_can_be_parsed, test_docx_resume_can_be_parsed, test_unsupported_file_is_rejected, test_original_resume_is_immutable, test_optimized_resume_creates_new_version, test_generated_pdf_contains_selectable_text, test_resume_version_is_linked_to_source_job.

12.7 URL Security (SSRF): test_localhost_url_is_rejected, test_private_ipv4_destination_is_rejected, test_loopback_ipv6_is_rejected, test_link_local_metadata_destination_is_rejected, test_redirect_to_private_ip_is_rejected, test_unsupported_scheme_is_rejected, test_url_timeout_is_handled.

12.8 End-to-End Scenario: Create Profile A (DevOps/Cloud) & Profile B (Cybersecurity/VAPT) → upload & parse both resumes → import DevOps job via screenshot → extract, review, confirm → verify 1 canonical JobPosting → evaluate against both profiles (2 ProfileJobEvaluation rows) → re-import same job via URL → verify existing JobPosting reused with zero duplicate creation → generate job-specific resume for Profile A → verify Profile B remains untouched → restart app and verify persistence.

13. Cursor Execution Rules
Implement one milestone at a time (start with Milestone 1A only).

Keep business logic inside services/, never in FastAPI route handlers.

Never commit .env, SQLite .db files, uploaded resumes, or data/imports/ artifacts.

At the end of each milestone, output a report listing created/modified files, migrations, endpoints, pytest results, and known issues, then wait for approval before starting the next milestone.