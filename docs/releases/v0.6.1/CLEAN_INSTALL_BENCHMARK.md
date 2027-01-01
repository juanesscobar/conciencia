# Clean Install Benchmark — v0.6.1

## Environment used for the measurements

| Item | Value |
|---|---|
| Host | Windows 11 x64 (`LAPTOP-9IR9HR87`), PowerShell |
| Python | 3.11.3 (venv created from `mission-control/.venv311`) |
| Install mode | **clean venv** `%TEMP%\conciencia clean venv`, wheel-only install (never saw the repo on `sys.path`) |
| Working directory | `%TEMP%\conciencia test home` (path **with spaces**) |
| `CONCIENCIA_HOME` | `%TEMP%\conciencia bench home` |
| DB | SQLite `%CONCIENCIA_HOME%\data\conciencia.db` |
| Provider | `simulated` (no API keys set, no `.env`) |
| Docker / WSL / virtualization | not used |

## Measured results (Profile A)

| Metric | Measured | Target |
|---|---|---|
| Time to install (venv + `pip install` wheel, already on disk) | ~45 s (includes downloading 31 packages) | — |
| `conciencia setup --local` | **5.06 s** | — |
| `conciencia doctor` | **3.19 s** | — |
| `conciencia demo` (first simulated mission, incl. 1 approval gate) | **3.99 s** | — |
| **Time to First Mission (setup → demo completed)** | **12.24 s** | < 5 min ✅ |
| Commands required (clone → mission completed) | **4** (`install`, `setup --local` included by installer, `demo`) | — |
| API keys required | **0** | 0 ✅ |
| External execution calls during the demo | **0** (simulated provider) | 0 ✅ |
| Real cost during the demo | **$0.00** | $0 ✅ |
| Virtualization / Docker / WSL required | **no** | no ✅ |
| Uncontrolled tracebacks in documented negative cases | **0** | 0 ✅ |
| Wheel size | 416 872 bytes (~407 KB) | — |
| Installed packages in clean venv (core only) | 31 | — |
| `pip check` | `No broken requirements found.` | — |
| Tests | 508 passed, 4 skipped (PG-only), 0 failed · 238.97 s | — |
| New tests added | 24 (`tests/test_dx_v061.py`) | — |
| Platforms really executed | Windows 11 x64 (Python 3.11.3) | — |
| Platforms pending (CI matrix prepared, not run here) | Ubuntu, macOS | — |

### Before / after

| Scenario | v0.6.0 | v0.6.1 |
|---|---|---|
| `pip install .` then `conciencia --version` in a clean venv | ❌ `ModuleNotFoundError: psycopg` (and after that `numpy`, `fastapi`, `jose`) | ✅ `conciencia 0.6.1` |
| `conciencia doctor` with no DB / empty DB | ❌ traceback (`no such table: settings`) | ✅ `NOT_INITIALIZED` + `conciencia setup --local` |
| Local SQLite setup | ⚠️ only `init --local` shelling out to `seed_agents.py`; no runtime/agent/admin bootstrap | ✅ `setup --local` (idempotent, in-process) |
| Relative SQLite URL from repo root | ❌ `backend/backend/missioncontrol.db` | ✅ CWD-based resolution |
| First mission without API keys | ❌ agent provider (openrouter) blocked → mission failed | ✅ simulated provider, mission completed, $0 |
| Docker quickstart | ❌ required secrets + corrupted interpolation | ✅ `docker-compose.quickstart.yml` + `scripts/quickstart.*` (static validation only; see below) |
| `docker compose` interpolation | ❌ `${POST…WORD}`, `redis://:***}` | ✅ `${POSTGRES_PASSWORD}`, `${REDIS_PASSWORD}` |

### Commands used for the measurement

```powershell
# 1. build wheel (from the worktree)
cd backend
python -m pip wheel . --no-deps -w dist          # -> conciencia_platform-0.6.1-py3-none-any.whl

# 2. clean venv + wheel-only install
python -m venv "%TEMP%\conciencia clean venv"
& "$env:TEMP\conciencia clean venv\Scripts\python.exe" -m pip install backend\dist\conciencia_platform-0.6.1-py3-none-any.whl

# 3. profile A flow from a path with spaces
$env:CONCIENCIA_HOME = "$env:TEMP\conciencia bench home"
& "conciencia.exe" setup --local     # 5.06 s
& "conciencia.exe" doctor            # 3.19 s
& "conciencia.exe" demo              # 3.99 s
```

## Pending measurements

- Original Windows test machine `C:\Users\Pc juan\mission-control` (see `WINDOWS_RETEST.md`) — not available from this session.
- Linux / macOS (CI matrix `cli-clean-install` prepared in `.github/workflows/ci.yml`, not executed here).
- Docker quickstart end-to-end (`scripts/quickstart.ps1`) — Docker Desktop is not operational on this host.
