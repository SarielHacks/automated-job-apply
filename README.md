# Job Assistant

Local-first job search and resume intelligence platform (Phase 1 / Milestones 1A–1G).

The backend is FastAPI + SQLite. The frontend is Next.js (App Router). Gemini API keys are stored in the OS keyring — never in `.env`.

## Prerequisites

- Python 3.11+ (Windows: [pyenv-win](https://github.com/pyenv-win/pyenv-win) is recommended)
- Node.js 20+
- Playwright Chromium (used for selectable-text resume PDF export)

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
alembic current   # expect a65ca5691dc4 (head)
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

## Tests

All default tests mock Gemini. No live API key is required for `pytest`.

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pytest -v
```

Optional live smoke (requires a real keyring key):

```powershell
pytest -v -m live
```

Acceptance coverage for Section 12 lives under `backend/app/tests/integration/` and `backend/app/tests/acceptance/` (including dual-profile E2E + restart persistence).

## Data layout (local artifacts — gitignored)

| Path | Purpose |
|------|---------|
| `data/database/*.db*` | SQLite database |
| `data/profiles/{profile_id}/resumes/` | Original / optimized / job-specific resume files |
| `data/imports/{import_id}/` | Screenshot / text / URL import artifacts |
| `data/logs/application.log` | Rotating application log |

## Documentation

- [`docs/IMPLEMENTATION_SPEC.md`](docs/IMPLEMENTATION_SPEC.md) — engineering source of truth
- [`docs/SRS.md`](docs/SRS.md) — product requirements
- [`docs/DATABASE_DESIGN.md`](docs/DATABASE_DESIGN.md) — schema + ER diagram
- [`docs/API_REFERENCE.md`](docs/API_REFERENCE.md) — `/api/v1` endpoints
- [`docs/DEVELOPMENT_LOG.md`](docs/DEVELOPMENT_LOG.md) — Milestone 1A–1G log

## Repository hygiene

`.gitignore` excludes `.env`, SQLite databases, `data/profiles/`, `data/imports/`, `data/logs/`, `.venv/`, and `node_modules/`. Never commit API keys or uploaded resumes.
