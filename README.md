# Job Assistant

Local-first job search and resume intelligence platform. Milestone 1A provides the repository foundation, SQLite schema, and candidate profile API.

## Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\alembic upgrade head
.\.venv\Scripts\uvicorn app.main:app --reload
```

API base path: `http://127.0.0.1:8000/api/v1`

## Frontend

```powershell
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:3000`.

## Tests

```powershell
cd backend
.\.venv\Scripts\python -m pytest
```

Store the Gemini API key in the OS keyring. Do not put it in `.env`.
