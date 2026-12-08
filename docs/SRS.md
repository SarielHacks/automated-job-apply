# Software Requirements Specification (SRS)
**AI-Powered Job Search, Resume Optimisation & Application Automation Platform**

* **Document Version:** 2.1 (Frozen Baseline)
* **Project Type:** Local-First AI-Powered Desktop/Web Application
* **Primary Development Environment:** Cursor (Google Antigravity optional)
* **Primary AI Integration:** Google Gemini API (`google-genai` SDK)
* **Application Architecture:** Local-first, multi-profile architecture

---

## 1. Project Overview

### 1.1 Objective
Develop a locally hosted, AI-powered job search and application automation platform that simplifies and automates the end-to-end job-hunting process. The application continuously identifies relevant job openings across multiple platforms, evaluates compatibility against a candidate's resume, optimises the resume per job description, supports manual job post imports (screenshots, URLs, pasted text), and assists with application submission across multiple independent candidate profiles.

### 1.2 Core Capabilities
1. Maintain isolated, independent candidate profiles.
2. Parse resumes into structured JSON and evaluate them against explainable ATS criteria.
3. Discover job opportunities continuously via scheduled searches and Gmail job alerts.
4. Import external job posts manually via single/multiple screenshots, clipboard paste, URLs, or raw text.
5. Deduplicate canonical job postings globally while tracking evaluations and applications independently per profile.
6. Prioritise opportunities using compatibility scores, posting freshness, and applicant competition.
7. Generate tailored, job-specific resume versions without fabricating experience.
8. Automate or assist with applications while flagging restricted workflows for human intervention.
9. Maintain a complete local audit history of imports, evaluations, resumes, and applications.

---

## 2. Functional Requirements

### FR-01: Resume Upload and ATS Score Analysis
* Support uploading resumes in **PDF** and **DOCX** formats (validated via file signatures, not extension alone).
* Extract content into a validated structured JSON representation.
* Evaluate the resume against transparent, explainable ATS-oriented parameters (structure, keyword coverage, skills alignment, experience, education, certifications, completeness, formatting).
* Target an optimisation score of **80/100 or higher**, treating scores as diagnostic estimates rather than guarantees.

### FR-02: AI-Powered Resume Optimisation
* Identify weaknesses and recommend improvements to summaries, skill representation, and experience bullet points.
* **Strict Rule:** Preserve actual candidate experience, qualifications, skills, dates, and achievements. Never fabricate history or credentials.

### FR-03: Automated Job Discovery
* Continuously discover job openings from configured sources (Gmail job alerts, public ATS boards such as Greenhouse/Lever/Ashby, and supported portals).
* Extract job title, company, location, work arrangement (remote/hybrid/onsite), experience requirements, posting date, description, and application URL.
* Deduplicate discovered listings against canonical job records.

### FR-04: Configurable Automated Search Schedule
* Support per-profile recurring discovery schedules (default intervals: 30 minutes, 60 minutes, or custom).
* Allow users to start, stop, pause, and resume automation, and view last/next execution timestamps and error logs.

### FR-05: Multiple Candidate Profiles
* Support multiple independent candidate profiles (e.g., Profile A for DevOps/Cloud Engineering; Profile B for Cybersecurity/VAPT).
* Each profile maintains isolated original resumes, optimised versions, job-specific resumes, preferences, evaluation scores, application history, Gmail connections, and browser session states (`user_data_dir`).
* **Strict Rule:** Never leak data or apply using another candidate's profile or resume.

### FR-06: Job Description-Based Resume Customisation
* Analyse each job description against the selected candidate's verified structured resume.
* Calculate a job-specific compatibility score and generate a tailored resume saved as a separate `ResumeVersion` (`CandidateName_CompanyName_JobRole_Date.pdf`).
* Original uploaded resumes must remain immutable.

### FR-07: Job Prioritisation and Competition Analysis
* Rank opportunities using a combined priority score factoring in compatibility score, skills match, experience fit, freshness, location preference, and applicant count (e.g., `<50` Very High, `50–100` High, `100–250` Medium, `>250` Lower).

### FR-08: Gmail Integration
* Connect per-profile Gmail accounts via Google OAuth 2.0.
* Ingest job alert emails, recruiter messages, confirmations, interview invites, and rejections.
* Support drafting and sending email-based applications with configurable user approval gates.

### FR-09: LinkedIn & Job Portal Integration
* Extract publicly accessible job metadata and URLs.
* Flag authentication walls, CAPTCHAs, or restricted flows for human intervention. Never bypass security or platform access controls.

### FR-10: Automated Application Submission
* Classify application workflows into:
  * **Category A (Fully Automatable):** Supported API/email or deterministic form submissions where authorised.
  * **Category B (Partially Automatable / Human-in-the-Loop):** Auto-fill fields, attach tailored PDF, draft screening answers, and pause before final submission for user approval.
  * **Category C (Manual Intervention Required):** Unsupported portals, CAPTCHAs, or complex assessments routed to the manual action queue.
* Never mark an application as submitted without verified confirmation.

### FR-11: Manual Intervention Dashboard
* Display queued opportunities with profile, job details, tailored resume, compatibility score, blocker reason, and status controls (`Pending Review`, `Ready to Apply`, `Applied Manually`, `Not Interested`, `Application Failed`).

### FR-12: Centralised Application Tracking
* Track lifecycle states (`Discovered`, `Analysed`, `Resume Generated`, `Pending Approval`, `Application Submitted`, `Application Confirmed`, `Interview Scheduled`, `Rejected`, `Not Selected`, `Withdrawn`) and summary metrics.

---

## 3. Manual Job Post Import & Image-Based Discovery (v2.1)

### FR-031: Manual Job Post Import
* Provide an **Add Job** entry point on the main dashboard supporting:
  * Single and multiple image uploads (`JPG`, `JPEG`, `PNG`, `WEBP`).
  * Clipboard image paste (`Ctrl+V` on Windows/Linux, `Cmd+V` on macOS).
  * Job posting URL submission.
  * Direct job description text paste.

### FR-032: Multimodal Image-Based Extraction
* Process uploaded screenshots via the `google-genai` SDK using Pydantic-enforced Structured Outputs.
* Extract job title, company, location, required experience, required/preferred skills, education, salary range, employment type, description, recruiter email, application URL, and posting date.
* Include `extraction_confidence`, `conflicts_detected`, `fields_requiring_review`, and typed `field_evidence` (`list[FieldEvidence]`) quoting supporting slides/text.
* Missing or unclear fields must remain `null`/empty rather than invented.
* Preserve raw original images under `data/imports/{import_id}/originals/` and store compressed derivatives (`<20 MB` payload safeguard) separately under `processed/`.

### FR-033: Job URL Submission & SSRF Security
* Process URLs in three tiers:
  1. **Tier 1 (Known ATS Connectors):** Public endpoints for Greenhouse, Lever, and Ashby.
  2. **Tier 2 (Playwright Rendering):** Headless rendering starting with `domcontentloaded`, semantic content selector waits, and configurable timeouts (`networkidle` optional only).
  3. **Tier 3 (Manual Fallback):** Prompt user to upload a screenshot or paste text if blocked or login-walled.
* **SSRF Protection:** Permit only HTTP/HTTPS; block localhost, loopback, RFC1918 private IPs, link-local (`169.254.0.0/16`), cloud metadata endpoints, unsafe ports, and unsafe redirects.

### FR-034: Direct Job Description Input
* Accept raw pasted text from social posts, messaging forwards, or restricted pages and structure it through the same Gemini extraction schema.

### FR-035: Multi-Image Consolidation & Conflict Detection
* Send all images belonging to one job post in a single multimodal Gemini request.
* Consolidate details across slides and surface contradictions in `conflicts_detected` for user review.

### FR-036: Candidate Profile Recommendation & Confirmation
* Pass lightweight active profile summaries in `system_instruction` to return a `ProfileMatch` suggestion (`recommended_profile_id`, `match_score`, `match_reason`).
* Validate the suggested profile ID against SQLite, recalculate match metrics server-side, and require user confirmation before binding the workflow.

### FR-037: Human-Supervised Import Workflow
1. User opens **Add Job** and provides images, URL, or text.
2. Gemini extracts structured data and profile suggestion.
3. Application displays editable preview highlighting evidence, conflicts, and review flags.
4. User corrects fields and confirms profile assignment.
5. System runs duplicate detection, persists canonical job + profile evaluation, and triggers tailoring/tracking.

### FR-038: Two-Tier Duplicate Detection
* **Tier 1 (Global `JobPosting` Deduplication):** Check exact external source job ID, canonical URL (stripping UTM/tracking parameters while keeping job-identifying query params), normalised company/title, RapidFuzz token similarity (`>=85%`), and location. Reuse existing `JobPosting` records rather than creating duplicates.
* **Tier 2 (Profile-Specific Evaluation/Application Check):** If the canonical job already exists, create a new `ProfileJobEvaluation` for a different profile, or surface the existing evaluation/application if the same profile already processed it.

### FR-039 & FR-040: Import Audit History & UI
* Retain every `JobImport` record (with nullable `job_id` until confirmed), original files, extraction JSON, timestamps, and user edits.
* Support drag-and-drop, file picker, clipboard paste, thumbnail preview/removal, URL extraction, and text paste in the **Add Job** modal.

---

## 4. Non-Functional Requirements
* **NFR-01 Local-First:** All databases, resumes, import artifacts, and logs reside locally by default.
* **NFR-02 Security & Privacy:** Store API keys and OAuth tokens in the OS keyring (`keyring`), enforce SQLite `PRAGMA foreign_keys=ON`, isolate profile directories, and support profile archival.
* **NFR-03 Reliability:** Graceful handling of API errors, timeouts, rate limits, and database transactions; zero duplicate submissions.
* **NFR-04 Modularity & Configurability:** Configurable Gemini model IDs, search intervals, similarity thresholds, and approval gates.

---

## 5. Development Phases
* **Phase 1 (Milestones 1A–1G):** Foundation, SQLite/Alembic schema, Multi-Profile CRUD, Resume Parsing & Structured JSON, Explainable ATS Scoring & PDF Generation, Manual Job Import (Images/Clipboard/URL/Text), Gemini Structured Extraction & Review, Global/Profile Deduplication, and Integration Testing.
* **Phase 2:** Scheduled Discovery Engine & Gmail Job Alert Ingestion.
* **Phase 3:** Automated & Semi-Automated Playwright Application Workflows + Manual Intervention Queue.
* **Phase 4:** Email Status Tracking (Confirmations, Interviews, Rejections) & Analytics Dashboard.