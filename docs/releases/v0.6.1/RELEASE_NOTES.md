# Conciencia Platform v0.6.1 — Release Notes

**Theme: Developer Experience, Distribution & Cross-Platform Reliability**

Goal: a developer with Python 3.11+ can go from zero to a completed (simulated) first mission in well under five minutes — no Docker, no WSL, no virtualization, no API keys.

## Highlights

### Try it locally in minutes

```powershell
# Windows PowerShell
git clone https://github.com/juanesscobar/mission-control.git
cd mission-control
.\scripts\install.ps1
.venv\Scripts\Activate.ps1
conciencia demo
```

```bash
# Linux / macOS
git clone https://github.com/juanesscobar/mission-control.git
cd mission-control
sh scripts/install.sh
. .venv/bin/activate
conciencia demo
```

Measured on Windows 11 / Python 3.11.3 (clean venv, wheel-only install): `setup --local` 5.06 s + `doctor` 3.19 s + `demo` 3.99 s ≈ **12 s to first mission**.

### New commands

- `conciencia setup --local` — idempotent workspace bootstrap: schema, 11 built-in agents, simulated runtime, local approver. No server, no scheduler, no API keys, never deletes data.
- `conciencia demo` — deterministic simulated first mission: create → plan → run → human approval gate → completion, with traceability (audit events) and simulated costs ($0, no external calls).
- `conciencia --version` — prints `conciencia 0.6.1`.

### Diagnostics you can act on

`doctor`, `health` and `status` now use one vocabulary: **READY / DEGRADED / NOT_INITIALIZED / BLOCKED**. They never query missing tables and never print tracebacks for configuration problems; every non-ready state ends with a `Next step:` command.

```
Conciencia Platform
[OK] python        3.11.3
[OK] cli           conciencia 0.6.1
[OK] database      conexion ok
[not_initialized] schema   database is empty (no tables)
Overall: NOT_INITIALIZED  (state: NOT_INITIALIZED)
Next step:
  conciencia setup --local
```

### Paths and configuration

- New `app/paths.py`: Windows/Linux/macOS, paths with spaces and Unicode.
- Precedence: explicit flag → `DATABASE_URL` → `CONCIENCIA_LOCAL_MODE` → `$CONCIENCIA_HOME/config.json` → default.
- Relative SQLite URLs resolve against the CWD (fixes `backend/backend/missioncontrol.db`).
- Local profile data lives outside the repo: `~/.conciencia/data/conciencia.db` (`CONCIENCIA_HOME` to override).

### Simulated runtime is explicit and honest

`LLM_PROVIDER=simulated` selects an offline deterministic provider: no API key, no network, `cost_usd = 0`, results flagged `simulated: true`. Governance is not bypassed — approval gates, budget reservations and audit events run unchanged. SQLite is not claimed to be equivalent to PostgreSQL for concurrency guarantees.

### Distribution

- `pyproject.toml` 0.6.1 now ships the `app` package (previously the wheel contained only `cli.py`), with core deps slimmed and extras: `web`, `agents`, `worker`, `dev`, `all`.
- New installers: `scripts/install.ps1`, `scripts/install.sh` (auditable — they print every command; idempotent; no global PATH or policy changes).
- Docker: repaired `${POSTGRES_PASSWORD}` / `${REDIS_PASSWORD}` interpolation in `docker-compose.yml`; added HTTP-only `docker-compose.quickstart.yml` (SQLite volume, no TLS, required random `SECRET_KEY`) plus `scripts/quickstart.{ps1,sh}`.
- CI: new `cli-clean-install` job — real matrix Windows / Ubuntu / macOS, Python 3.11, wheel-only clean venv, negative cases and the simulated demo.

### Tests

- `backend/tests/test_dx_v061.py`: 24 new tests (paths, bootstrap idempotency, diagnostics, simulated provider, demo, packaging/compose hygiene).
- Full suite: **508 passed, 4 skipped (PostgreSQL-only), 0 failed**.

## Fixes by identifier

| ID | Summary |
|---|---|
| DX-001 | Docker quickstart completed (compose repaired, HTTP quickstart profile, generated secret) |
| DX-002 | PowerShell + Bash instructions separated; no `export` in PowerShell |
| DX-003 | Activation/PATH guidance in README + installers |
| DX-004 | SQLite relative path resolution no longer produces `backend/backend/...` |
| DX-005 | Actionable errors and next steps instead of tracebacks |
| DX-006 | CLI database bootstrap (`conciencia setup --local`) |
| DX-007 | `doctor` works on empty/uninitialized databases |
| DX-008 | Wheel/package includes `app` and works in a clean venv (publication still pending approval) |
| DX-009 | Core install no longer pulls the LangChain/OpenAI stack (optional `agents` extra) |
| DX-010 | Bootstrap decoupled from the FastAPI server (shared module) |
| DX-011 | Local admin uses a random single-use password; seeds idempotent and non-destructive |
| DX-012 | Encoding issue diagnosed (PowerShell ANSI decoding); no mass conversion |

## Known limitations

- `conciencia` is available when the venv is activated (no global PATH modification by design).
- Docker quickstart validated statically only (Docker Desktop not operational on the test host).
- Linux/macOS and the original Windows machine remain to be exercised via CI / `WINDOWS_RETEST.md`.
- Alembic migrations and `scripts/` are not packaged inside the wheel.
- Not published to PyPI / GitHub Releases / Docker registry — requires owner approval.

## Full evidence pack

`docs/releases/v0.6.1/`: `BASELINE.md`, `DX_AUDIT.md`, `IMPLEMENTATION_REPORT.md`, `TEST_EVIDENCE.md`, `CLEAN_INSTALL_BENCHMARK.md`, `RELEASE_READINESS.md`, `RELEASE_NOTES.md`, `WINDOWS_RETEST.md`.
