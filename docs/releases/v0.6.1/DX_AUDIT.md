# DX Audit — Conciencia v0.6.1 (findings DX-001 … DX-012)

Each finding lists: root cause → fix (file:line or module) → verification.

| DX | Severity | Status in this RC |
|---|---|---|
| DX-001 Docker quickstart incomplete | P1 | **Fixed** (compose repaired + new quickstart profile) |
| DX-002 Quickstart incompatible with PowerShell | P0 | **Fixed** (documentation, both shells documented) |
| DX-003 install / PATH | P1 | **Documented + addressed** (`setup --local` hint, installer prints activation; `conciencia` still lives in the venv Scripts/Bin dir — see Limitations) |
| DX-004 wrong SQLite path resolution | P0 | **Fixed** (`app/paths.py`, CWD-based resolution, no `backend/backend`) |
| DX-005 non-actionable errors / tracebacks | P0 | **Fixed** for the documented negative cases (doctor/health/status/setup/demo) |
| DX-006 missing DB bootstrap in the CLI | P0 | **Fixed** (`app/db_bootstrap.py` + `conciencia setup --local`) |
| DX-007 doctor crashes on an empty DB | P0 | **Fixed** (`schema_status` gate before any query) |
| DX-008 public distribution unavailable | P0 | **Fixed packaging** (`pyproject`: `packages.find include ["app*"]`, version 0.6.1, extras split). **Not published** (publication requires approval) |
| DX-009 dependency resolution time | P1 | **Partially fixed** (core/extras split, heavy LLM stack moved to optional extras; `pip check` clean on core). Full pin audit pending |
| DX-010 bootstrap coupled to the server | P0 | **Fixed** (`bootstrap_schema()` shared by API lifespan and CLI; no scheduler/workers in CLI path) |
| DX-011 seeds and security | P0 | **Partially fixed** (local admin uses a random single-use password, seeds never overwrite existing users; `entrypoint.sh` still `|| true` on agent seeding → see Pending) |
| DX-012 cross-platform encoding | Info | **Diagnosed**: source is UTF-8; mojibake came from PowerShell ANSI decoding. No mass conversion |

---

## DX-001 — Docker Quickstart incomplete

**Root cause.** `docker-compose.yml` required `POSTGRES_PASSWORD`, `REDIS_PASSWORD`, `SECRET_KEY` (`${VAR:?…}`), the README promised `docker compose up -d --build` with no `.env` step, and the `backend.environment` lines were additionally corrupted by an earlier secret-redaction pass:

- `DATABASE_URL=postgresql://missioncontrol:${POST…WORD}@db:5432/missioncontrol`
- `REDIS_URL=redis://:***}@redis:6379/0`

So Compose could not interpolate the backend environment at all (syntax/placeholder errors), and even after fixing that the required variables were unset.

**Fix.**
- Repaired the two corrupted environment lines to `${POSTGRES_PASSWORD}` / `${REDIS_PASSWORD}` (`docker-compose.yml`).
- Repaired the dev compose `DATABASE_URL` (was `***`).
- Added `docker-compose.quickstart.yml`: HTTP only, **no TLS certificates**, no Postgres/Redis requirement (SQLite volume + single uvicorn worker), simulated LLM provider, `SECRET_KEY` **required** (`${SECRET_KEY:?…}`) with no static default, health check, only 8000/8080 published.
- Added `scripts/quickstart.ps1` (Windows) and `scripts/quickstart.sh` (Linux/macOS) which generate a random `SECRET_KEY` into `.env` (if absent) and run Compose.
- `.env.example` documents the generation command; no real secret values are committed.

**Verification.** `test_docker_compose_has_no_redacted_interpolation_placeholders` and `test_quickstart_compose_requires_secret_and_has_no_tls` (tests/test_dx_v061.py). Full `docker compose up` was **not executed** on this machine (Docker Desktop not running) → pending external validation (see TEST_EVIDENCE).

## DX-002 — Quickstart incompatible with PowerShell

**Root cause.** `export VAR=…` examples only; no activation instructions; working directory implicit.

**Fix.** README now has two separate blocks, **PowerShell** and **Bash**, plus an explicit note that no environment variables are required for the local profile (state lives in `$CONCIENCIA_HOME`, default `~/.conciencia`). `docs/DEVELOPMENT.md` updated identically.

## DX-003 — Install / PATH

**Root cause.** The console script is created inside the virtual environment. Outside an activated venv the shim is not on `PATH`.

**Fix / guidance.** `conciencia setup --local` prints the next steps, the installers (`scripts/install.ps1`, `scripts/install.sh`) finish by printing the activation command, and README states both forms:
`& .venv\Scripts\Activate.ps1` or `.venv\Scripts\conciencia.exe …`.
No global `PATH` mutation is performed on purpose (see authorization limits).

## DX-004 — SQLite path resolution

**Root cause.** `cli._cli_database_url` resolved relative SQLite paths against `_BACKEND_DIR` (the package directory). Running from the repo root with `sqlite:///./backend/missioncontrol.db` produced `…/mission-control/backend/backend/missioncontrol.db`.

**Fix.** New `app/paths.py`:
- precedence: explicit `--db` > `DATABASE_URL` > `CONCIENCIA_LOCAL_MODE` > `$CONCIENCIA_HOME/config.json` > default;
- relative SQLite URLs resolve against `CONCIENCIA_WORKSPACE` or the **current working directory** (never the package dir);
- Windows drive paths are normalized to forward slashes; spaces and Unicode paths go through `pathlib`;
- the local profile DB lives outside the repo: `$CONCIENCIA_HOME/data/conciencia.db` (default `~/.conciencia/data/conciencia.db`).
- `app/config.py` uses the same resolver and falls back to the local profile when no PostgreSQL driver is installed (core-only install).

**Verified** with unit tests (spaces, Unicode, Windows drive, `:memory:`, precedence) and a real command executed from a directory with spaces in its name.

## DX-005 — Non-actionable errors

**Root cause.** Configuration problems surfaced as raw SQLAlchemy tracebacks.

**Fix.** `doctor`, `health`, `status`, `setup`, `demo` never raise tracebacks for the documented negative cases; each prints a short diagnosis and a `Next step:` command. Exit codes are documented in `IMPLEMENTATION_REPORT.md`. JSON output is stable and machine-readable.

## DX-006 — Missing DB bootstrap in CLI

**Fix.** `app/db_bootstrap.py::bootstrap_database()` is the single idempotent bootstrap:

- registers all models, creates missing tables, adds missing columns (`sync_schema`, additive only);
- creates data directories, resolves paths consistently;
- writes the bootstrap marker (`settings.CONCIENCIA_BOOTSTRAP`);
- configures the deterministic **simulated** provider when no provider is configured (never overwrites an existing one);
- upserts the 11 built-in agents **by role** (no duplicates, no deletions);
- creates a local approver (`admin`, role `ceo`) only if `users` is empty, with a random password (printed once) or `CONCIENCIA_LOCAL_ADMIN_PASSWORD`;
- never starts FastAPI/schedulers/workers, never calls external services, never requires API keys.

Exposed as `conciencia setup --local [--db URL] [--json]`.

## DX-007 — `doctor` fails on an empty DB

**Root cause.** `execution_overview(db)` → `get_runtime_configs` → `_db_setting` → `SELECT settings` on a nonexistent table.

**Fix.** `schema_status(db)` (read-only, never raises) runs first. When the schema is not `READY`, `execution_overview` is **not** called and the check is reported as `not_initialized` with `conciencia setup --local` as the next step. `status` and `health` use the same gate.

States: `READY`, `DEGRADED`, `NOT_INITIALIZED`, `BLOCKED`. Backwards compatibility: `doctor --json` keeps `overall` with its legacy vocabulary (`READY`, `READY WITH LIMITATIONS`, `BLOCKED FOR MISSION EXECUTION`) and adds `state`.

## DX-008 — Public distribution

**Root cause (found during audit, more severe than reported).** `[tool.setuptools] py-modules = ["cli"]` meant the wheel contained **only** `cli.py` — no `app` package. Editable installs masked this because the repo was on `sys.path`. Installing the wheel in a clean venv failed immediately: `ModuleNotFoundError: No module named 'psycopg'`, then `numpy`, then `fastapi` (`webmcp.demo_app`), then `jose`/`passlib`.

**Fix.**
- `pyproject.toml`: version `0.6.1`, `packages.find include = ["app*"]`, core dependencies reduced to what the CLI needs (`passlib[bcrypt]` added), heavy stacks moved to optional extras `web`, `agents`, `worker`, `dev`, `all`.
- Import-chain hardening so the core CLI does not require web/agents extras:
  - `app/config.py`: no PostgreSQL driver → local SQLite profile instead of crashing at import time;
  - `app/db_bootstrap.py`: hashes the local admin password with passlib directly (no `fastapi`/`jose` import);
  - `app/modules/leadhunter/embeddings.py`: `numpy` optional (embeddings report `disabled` without it);
  - `app/services/webmcp/__init__.py`: `demo_app` (fastapi) imported lazily via `__getattr__`.
- **Verified** by building `conciencia_platform-0.6.1-py3-none-any.whl` (416 KB, 210 files, 204 `app/*`) and installing it in a clean venv (see TEST_EVIDENCE / CLEAN_INSTALL_BENCHMARK).

**Not done (needs approval):** publishing to PyPI, GitHub Release artifacts, Docker image publication.

## DX-009 — Dependency resolution

**Actions.** Core install no longer pulls the LangChain/OpenAI stack (those are in the `agents` extra), which removes the backtracking source from the Profile A install. `pip check` was run on the clean venv (clean). `email-validator==2.1.0` remains pinned in `requirements.txt` (used by the web stack); the deprecation warning is acknowledged and left for a dedicated dependency PR (no blind upgrade).

## DX-010 — Bootstrap coupled to the server

`app/main.py::_bootstrap_schema` now calls `bootstrap_schema(engine)` from `app.db_bootstrap` — same function the CLI uses. The CLI path never imports `app.main` and never starts the scheduler.

## DX-011 — Seeds and security

- `scripts/seed_agents.py` is now a thin wrapper over `app/services/builtin_agents.py::seed_builtin_agents` (single source of truth, idempotent, never deletes).
- Local admin: random password per creation, printed once, never overwritten if the user exists (same safety as before), overridable via `CONCIENCIA_LOCAL_ADMIN_PASSWORD`.
- Demo data (`scripts/seed.py`, static example passwords) remains for the demo/web stack and is documented as **not** for production.
- Pending: `entrypoint.sh` still swallows agent-seed failures (`|| true`) and `seed_local_admin.py` behaviour on production first boot deserves an explicit gate (see RELEASE_READINESS).

## DX-012 — Cross-platform encoding

Source files are UTF-8. The `automÃ¡ticamente` / `âœ…` artifacts reproduced on Windows PowerShell are a **decode** artifact: Windows PowerShell 5.1 reads BOM-less files using the ANSI code page. This release adds no mass conversion. CLI output streams are reconfigured to UTF-8 (`errors="replace"`), and the new code avoids emoji in printed output.
