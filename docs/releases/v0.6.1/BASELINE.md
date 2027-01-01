# GATE A — Baseline (v0.6.1 Developer Experience)

Date: 2027-01-01 · Reference environment: Windows 11 x64 (`LAPTOP-9IR9HR87`), PowerShell, Python 3.11.3 (`.venv311`), no Docker Desktop, no WSL.

## 1. Repository state (discovery)

| Item | Value |
|---|---|
| Repo | `C:\Users\<user>\.openclaw\workspace\mission-control` |
| Canonical remote | `https://github.com/juanesscobar/mission-control` |
| Active branch at discovery | `governance/g4-reliable-execution` @ `6304111` |
| Other remote branches | `origin/v2-refactor` (default), `origin/main`, `origin/feat/cap-gtm-001-*` |
| Release branch created | `release/v0.6.1-developer-experience` (isolated worktree `tmp/v061-dx`) |
| Unrelated work left untouched | unstaged `backend/app/routers/tracking.py`, untracked `*.db.bak-*`, `artifacts/`, prompt files |
| Existing worktrees preserved | `mission-control-intake-hardening`, `tmp/g1-baseline`, `tmp/g2-before-src`, `tmp/g3-before-src`, `tmp/g4-before-src`, `tmp/gov-harness/src-23bfbe7` |

No reset, rebase, stash or destructive operation was performed. All work for this release lives on the isolated branch/worktree.

## 2. Product surface inspected

- `backend/pyproject.toml` (version `0.6.0`, `py-modules = ["cli"]`), `requirements.txt`, `requirements-dev.txt`
- `backend/cli.py` (~4.1k lines, Typer app `conciencia`)
- `backend/app/main.py` (`_bootstrap_schema` → `Base.metadata.create_all` + `sync_schema`, then scheduler)
- `backend/app/database.py`, `backend/app/config.py`, `backend/app/db_sync.py`
- `backend/app/services/{capability_readiness,llm,llm_harness/*,workflow_engine,mission_service,approval_service}.py`
- `backend/alembic/` (24 revisions; PostgreSQL-specific DDL) and `backend/migrate.py`
- `backend/scripts/{seed,seed_agents,seed_local_admin}.py`, `backend/entrypoint.sh`
- `docker-compose.yml`, `docker-compose.dev.yml`, `.env.example`, `nginx/nginx.conf`
- `.github/workflows/ci.yml` (single job: ubuntu + Postgres + 56 pytest files)
- Governance G0–G4 work present on the branch (budget reservations, action authorization, execution outbox/leases/fencing, approval RBAC).

## 3. Baseline tests

Command (worktree, unmodified HEAD):

```
cd tmp/v061-dx/backend
python -m pytest tests -q --no-header -p no:cacheprovider   # Python 3.11.3 (mission-control/.venv311)
```

Result: **484 passed, 4 skipped, 24 warnings in 192.55 s** (wall 214 s).
The 4 skipped are the PostgreSQL-only governance suites (`test_governance_g{1..4}_pg.py`), skipped because `GOV_TEST_DATABASE_URL` is not set.

## 4. Baseline reproduction of the reported DX findings

Reproduced on this machine before any change:

| DX | Reproduced? | Evidence |
|---|---|---|
| DX-001 Docker quickstart incomplete | Yes (static) | `docker-compose.yml` required `${POSTGRES_PASSWORD:?…}` and `${SECRET_KEY:?…}`, README promised a 3-command start; moreover lines `DATABASE_URL` / `REDIS_URL` contained redaction-damaged placeholders (`${POST…WORD}`, `redis://:***}`), so `docker compose` could not even interpolate them |
| DX-002 Quickstart not PowerShell-compatible | Yes | README/DEVELOPMENT used `export DATABASE_URL=…` |
| DX-003 PATH after install | Yes | `conciencia` only resolvable with the venv activated or via `.venv\Scripts\conciencia.exe` |
| DX-004 SQLite path resolution | Yes | `_cli_database_url` resolved relative paths against `backend/` → `backend/backend/missioncontrol.db` |
| DX-005 non-actionable errors | Yes | empty-DB `doctor` raised a traceback |
| DX-006 missing schema bootstrap in CLI | Yes | `conciencia init --local` shelled out to `seed_agents.py`; no unified CLI bootstrap |
| DX-007 `doctor` on an empty DB | Yes | `execution_overview(db)` → `get_runtime_configs` → `SELECT settings` → `OperationalError: no such table: settings` |
| DX-008 public distribution unavailable | Yes (static) | `pyproject.toml` shipped only `cli.py` (`py-modules = ["cli"]`); the `app` package was **not** in the wheel, so a non-editable install was broken even locally |
| DX-009 slow dependency resolution | Yes (structure) | `requirements.txt` pins the LangChain/OpenAI stack; `pyproject` declares a small core set; `email-validator==2.1.0` still pinned |
| DX-010 bootstrap coupled to the server | Yes | `_bootstrap_schema()` lived in `app/main.py` lifespan |
| DX-011 seeds and security | Yes | `seed_local_admin.py` generated a random password only when the var was absent (OK), but `entrypoint.sh` ran `seed_agents.py \|\| true` and `seed.py` contains demo users with static passwords |
| DX-012 cross-platform encoding | Diagnostic | Files are UTF-8; the `automÃ¡ticamente` artifacts come from PowerShell reading UTF-8 without BOM using the ANSI code page. No mass conversion performed (by design) |

## 5. Dependency / governance notes

- The local CLI profile uses SQLite, which is **not** claimed to be equivalent to PostgreSQL for concurrency guarantees (G1–G4 transactional/locking tests remain PostgreSQL-only and skipped here).
- `alembic` revisions are PostgreSQL-oriented; they were neither rewritten nor stamped on SQLite (see `IMPLEMENTATION_REPORT.md` §Migration strategy).
