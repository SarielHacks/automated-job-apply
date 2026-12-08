# Phase 2 Implementation Specification
**Automated Job Discovery, Scheduling, Gmail Alerts & Priority Engine**

* **Document Version:** 1.0
* **Product Baseline:** SRS v2.1 (FR-03, FR-04, FR-07, FR-08)
* **Implementation Scope:** Milestones 2A–2E
* **Dependencies:** Builds directly on Phase 1 (`JobPosting`, `JobImport`, `ProfileJobEvaluation`, `duplicate_service`, `evaluation_service`, `url_security`, `gemini_client`).

---

## 1. Phase 2 Engineering Rules
1. **Zero Duplicate Pipelines:** Automated discovery (ATS boards, portals, Gmail alerts) MUST feed into the existing `JobPosting` + `duplicate_service` + `ProfileJobEvaluation` pipeline. Never create separate job tables.
2. **Anti-Bot & Auth Compliance:** Never scrape authenticated LinkedIn pages or bypass CAPTCHAs. Ingest LinkedIn/Naukri opportunities via Gmail Job Alert emails (`FR-08`) and scrape only unauthenticated public ATS APIs (Greenhouse, Lever, Ashby) and public career feeds.
3. **Credential Security:** Store per-profile Gmail OAuth 2.0 tokens in OS `keyring` (`job-assistant-gmail-{profile_id}`). Never write OAuth tokens to `.env`, SQLite plaintext columns, or Git.
4. **Alembic Discipline:** Always use `render_as_batch=True` for SQLite migrations and verify `upgrade head` / `downgrade -1`.

---

## 2. Phase 2 Database Entities (Milestone 2A)

### `DiscoverySource`
* `id`: UUID primary key
* `source_type`: `greenhouse_board`, `lever_board`, `ashby_board`, `portal_feed`, `gmail_alerts`
* `name`: Human-readable label (e.g., `"Ashby - Linear"`, `"Infopark Jobs"`)
* `identifier`: Board token/slug, feed URL, or Gmail query filter
* `config_json`: JSON dict (optional connector parameters)
* `is_active`: Boolean (default `True`)
* `created_at`, `updated_at`: DateTime

### `ProfileSearchConfig`
* `id`: UUID primary key
* `profile_id`: Foreign key to `CandidateProfile.id` (unique per profile)
* `keywords`: JSON array of search queries (overrides/extends `target_roles`)
* `locations`: JSON array of preferred locations
* `work_modes`: JSON array (`["remote", "hybrid", "onsite"]`)
* `min_match_score`: Float (default `50.0`)
* `interval_minutes`: Integer (default `60`, minimum `15`)
* `is_enabled`: Boolean (default `False`)
* `is_paused`: Boolean (default `False`)
* `last_run_at`: Nullable DateTime
* `next_run_at`: Nullable DateTime
* `created_at`, `updated_at`: DateTime

### `DiscoveryRunLog`
* `id`: UUID primary key
* `profile_id`: Foreign key to `CandidateProfile.id`
* `source_id`: Nullable foreign key to `DiscoverySource.id`
* `trigger_type`: `scheduled` or `manual`
* `status`: `running`, `completed`, `partial_error`, `failed`
* `jobs_fetched`: Integer (default `0`)
* `jobs_new`: Integer (default `0`)
* `jobs_duplicate`: Integer (default `0`)
* `error_message`: Nullable Text
* `started_at`: DateTime
* `finished_at`: Nullable DateTime

---

## 3. Milestone Breakdown (2A–2E)
* **Milestone 2A — Discovery Models, Search Configs & APScheduler Foundation:** SQLAlchemy models, Alembic migration, `ProfileSearchConfig` & `DiscoverySource` CRUD API, `APScheduler` lifespan service (start/stop/pause/resume/run-now), and scheduler tests.
* **Milestone 2B — ATS Board & Public Portal Discovery Engine:** Extend Greenhouse/Lever/Ashby connectors for full board listing discovery + public career portal connector, deduplication integration, and discovery orchestrator.
* **Milestone 2C — Gmail Job Alert Ingestion (OAuth 2.0):** Keyring-backed Google OAuth 2.0 per profile, Gmail API alert parser (LinkedIn/Naukri/Indeed alerts), and Gemini fallback extraction for alert snippets.
* **Milestone 2D — Competition Analysis & Combined Priority Engine (`FR-07`):** Combined priority scoring (`match_score`, posting freshness, applicant count tiers, location/work-mode fit) persisted on `ProfileJobEvaluation.priority_score`.
* **Milestone 2E — Automation Control Center UI & Phase 2 E2E Suite:** Frontend scheduler controls, source manager, run logs viewer, priority-sorted Jobs feed, and mocked Phase 2 E2E acceptance suite.