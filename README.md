# Job Assistant

Local-first job search and resume intelligence platform (Phase 1 + Phase 2).

The backend is FastAPI + SQLite. The frontend is Next.js (App Router). Gemini API keys and Gmail OAuth tokens are stored in the OS keyring — never in `.env`.

## Prerequisites

- Python 3.11+ (Windows: [pyenv-win](https://github.com/pyenv-win/pyenv-win) is recommended)
- Node.js 20+
- Playwright Chromium (used for selectable-text resume PDF export)
- Optional for Gmail alerts: a Google Cloud OAuth client (Desktop or Web) with Gmail API enabled

## Backend setup

### Windows (PowerShell + pyenv-win)

```powershell
cd backend
pyenv install 3.12.7   # once
pyenv local 3.12.7
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -U pip
pip install -e ".[dev]"
```

If the project lives under a deep OneDrive path and pip/Playwright hits `MAX_PATH`, install packages to a short path and point Playwright browsers there:

```powershell
$env:PIP_TARGET = "C:\japkgs"
pip install -e ".[dev]" --target $env:PIP_TARGET
# Add C:\japkgs to PYTHONPATH or drop a .pth file into .venv\Lib\site-packages
$env:PLAYWRIGHT_BROWSERS_PATH = "C:\pw-browsers"
python -m playwright install chromium
```

### macOS / Linux

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -U pip
pip install -e ".[dev]"
playwright install chromium
```

### Database migrations

```powershell
# from backend/
alembic upgrade head
alembic current   # expect c2d4f8a91b03 (Phase 2 priority engine head)
```

SQLite files are created under `./data/database/` (auto-created). Foreign keys and WAL mode are enabled on every connection.

### Configure Gemini (keyring)

Do **not** put the key in `.env`.

1. Start the API (below).
2. Open the frontend **Settings** page, or call:

```powershell
curl -X POST http://127.0.0.1:8000/api/v1/settings/gemini-key `
  -H "Content-Type: application/json" `
  -d "{\"api_key\":\"YOUR_KEY\"}"
```

The key is stored via the OS keyring (`keyring` package). Status: `GET /api/v1/settings/gemini-status`.

### Run the API

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- API base: `http://127.0.0.1:8000/api/v1`
- OpenAPI docs: `http://127.0.0.1:8000/docs`
- Logs: `data/logs/application.log` (rotating; secrets redacted)

## Frontend setup

```powershell
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:3000`. Override the API URL with `NEXT_PUBLIC_API_BASE_URL` if needed (default `http://127.0.0.1:8000/api/v1`).

Production build check:

```powershell
npm run build
```

## Phase 2 — Automated discovery

Use the **Automation Control Center** at `/discovery` (also linked from the Dashboard).

### 1. Create dual profiles

Example profiles used in acceptance tests:

- Profile A: Godson — DevOps/Cloud
- Profile B: Jeslin — Cybersecurity/VAPT

Configure per-profile keywords, locations, work modes, min match score, and interval (30 / 60 / custom ≥ 15 minutes).

### 2. Add discovery sources

In the Control Center **Discovery sources manager**, add:

| Type | Identifier example |
|------|--------------------|
| `greenhouse_board` | Board token/slug (e.g. `acme`) |
| `lever_board` | Company site slug |
| `ashby_board` | Board/org slug (e.g. `linear`) |
| `portal_feed` | Public JSON/RSS career feed URL (SSRF-validated) |
| `gmail_alerts` | Optional Gmail search query (e.g. `from:jobs-listings@linkedin.com`) |

Sources are global; search filters and evaluations remain profile-scoped. Discovery never scrapes authenticated LinkedIn/Naukri pages — those arrive via Gmail alerts.

### 3. Connect Gmail (per profile)

1. Create a Google Cloud OAuth client and enable the Gmail API.
2. Store the OAuth **client id/secret** via the backend keyring helpers (never commit them). The app reads them through `gmail_oauth_service.get_oauth_client_config()` / Settings-compatible keyring entries.
3. On **Profiles**, use **Connect Gmail** for the selected profile. Tokens are saved under OS keyring service `job-assistant-gmail-{profile_id}`.
4. Add a `gmail_alerts` discovery source. The Control Center shows connection status next to that source and links back to `/profiles` if disconnected.

Redirect URI pattern: `/api/v1/profiles/{profile_id}/gmail/callback` (must match the Google Cloud client configuration).

### 4. Run & schedule

- **Run Discovery Now** executes the orchestrator immediately (ATS boards + portals + Gmail → filter → dedupe → evaluate with priority tiers).
- **Start / Pause / Resume / Stop** manage APScheduler intervals; `last_run_at` / `next_run_at` appear on the scheduler card.
- Execution history shows `completed` / `partial_error` / `failed` with expandable error details.

### 5. Priority feed

Confirmed/discovered jobs receive `priority_score` + `priority_tier` (`very_high` → `lower`). Dashboard cards surface high/very-high opportunities, active schedules, and jobs discovered today. Jobs page shows badges and priority breakdown.

## Tests

All default tests mock Gemini and Gmail/HTTP. No live API key is required for `pytest`.

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pytest -v
```

Optional live smoke (requires a real keyring key):

```powershell
pytest -v -m live
```

Acceptance coverage:

- Phase 1 dual-profile E2E + restart persistence under `backend/app/tests/acceptance/`
- Phase 2 dual-profile discovery / priority / scheduler E2E: `backend/app/tests/acceptance/test_phase2_e2e.py`

## Data layout (local artifacts — gitignored)

| Path | Purpose |
|------|---------|
| `data/database/*.db*` | SQLite application + optional scheduler jobstore |
| `data/profiles/{profile_id}/resumes/` | Original / optimized / job-specific resume files |
| `data/imports/{import_id}/` | Screenshot / text / URL import artifacts |
| `data/logs/application.log` | Rotating application log |

## Documentation

- [`docs/IMPLEMENTATION_SPEC.md`](docs/IMPLEMENTATION_SPEC.md) — Phase 1 engineering source of truth
- [`docs/PHASE2_SPEC.md`](docs/PHASE2_SPEC.md) — Phase 2 milestones (2A–2E)
- [`docs/SRS.md`](docs/SRS.md) — product requirements (FR-03/04/07/08 for discovery)
- [`docs/DATABASE_DESIGN.md`](docs/DATABASE_DESIGN.md) — schema + ER diagram (Phase 1 + 2)
- [`docs/API_REFERENCE.md`](docs/API_REFERENCE.md) — `/api/v1` endpoints
- [`docs/DEVELOPMENT_LOG.md`](docs/DEVELOPMENT_LOG.md) — Milestone 1A–2E log

## Repository hygiene

`.gitignore` excludes `.env`, SQLite databases, `data/profiles/`, `data/imports/`, `data/logs/`, `.venv/`, and `node_modules/`. Never commit API keys, OAuth tokens, or uploaded resumes.
