# Development Guide (local, no Docker)

Iterate fast with hot reload. Production uses Docker (see root README).

## 0. CLI-only profile (no web stack, no Postgres, no API keys)

If you only want to try the control plane (missions, approvals, audit,
simulated runtime):

```powershell
# PowerShell (Windows)
cd backend
py -3.11 -m venv ..\.venv
..\.venv\Scripts\python.exe -m pip install .
..\.venv\Scripts\conciencia.exe setup --local
..\.venv\Scripts\conciencia.exe doctor
..\.venv\Scripts\conciencia.exe demo
```

```bash
# Bash (Linux/macOS)
cd backend
python3 -m venv ../.venv
../.venv/bin/python -m pip install .
../.venv/bin/conciencia setup --local
../.venv/bin/conciencia doctor
../.venv/bin/conciencia demo
```

- Data lives in `~/.conciencia/data/conciencia.db` (`CONCIENCIA_HOME` overrides it).
- `setup --local` is idempotent: safe to re-run, never deletes data.
- No `export`/`$env:` variables are needed for this profile. In PowerShell use
  `$env:NAME='value'` (not `export`); in Bash use `export NAME=value`.

### Windows / PowerShell and UTF-8 (DX-012)

Source files are UTF-8 (no BOM). Windows PowerShell 5.1 decodes BOM-less files with the
ANSI code page, which shows `automÃ¡ticamente` / `âœ…` when you `Get-Content` them; the
files themselves are fine. Use one of:

```powershell
# PowerShell 7+ (recommended): UTF-8 by default
pwsh

# Windows PowerShell 5.1: force UTF-8 for the session
chcp 65001
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
Get-Content -Encoding UTF8 docs\DEVELOPMENT.md

# Never re-save files from a mis-decoded view: it corrupts the UTF-8 bytes
```

The `conciencia` CLI writes UTF-8 to stdout/stderr on every platform.

## Requirements

- Python 3.11+
- Node 18+
- (Optional) an LLM API key — DeepSeek: https://platform.deepseek.com

## 1. Backend

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate   |   Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
```

Create `backend/.env`:

```
DATABASE_URL=sqlite:///./missioncontrol.db
SECRET_KEY=dev-secret-change-me
LOCAL_ADMIN_PASSWORD=your-admin-password
```

Seed and run:

```bash
python scripts/seed_local_admin.py   # creates/resets the admin user
python scripts/seed_agents.py        # upserts the 8 agents
python -m uvicorn app.main:app --reload --port 8000
```

API docs: http://localhost:8000/docs

## 2. Frontend

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173
```

The Vite dev server proxies `/api` to the backend on port 8000.

## 3. Login

- User: `admin`
- Password: `LOCAL_ADMIN_PASSWORD` (env) — if unset and admin exists, the
  password is NOT modified; if admin doesn't exist, a random one is generated
  and printed at startup.

> The seed never hardcodes passwords (the repo is public). Password comes from
> `LOCAL_ADMIN_PASSWORD` / `ADMIN_PASSWORD` env or `.env`.

## Tests

```bash
cd backend
pytest
```

## Code conventions

- Backend: FastAPI routers under `app/routers` and domain modules under
  `app/modules`; docstrings in the style of existing modules.
- Frontend: dark terminal theme (`bg-bg-900`, `primary-400`, JetBrains Mono);
  API clients centralized in `frontend/src/services/api.ts`.
- Never commit secrets. Use `.env` / `.env.local` (gitignored).
