# Implementation Report — v0.6.1 Developer Experience

Branch: `release/v0.6.1-developer-experience` (worktree `tmp/v061-dx`), base `6304111` (`governance/g4-reliable-execution`).

## 1. Files added

| File | Purpose |
|---|---|
| `backend/app/paths.py` | Cross-platform config/path resolution, DB URL normalization, `$CONCIENCIA_HOME` |
| `backend/app/db_bootstrap.py` | Unified idempotent bootstrap (`bootstrap_schema`, `bootstrap_database`, `schema_status`) |
| `backend/app/services/builtin_agents.py` | Single source of truth for the 11 built-in agents + idempotent upsert |
| `backend/app/services/llm_harness/providers/simulated.py` | Offline deterministic provider (`cost_usd=0`, no API key, no network) |
| `docker-compose.quickstart.yml` | Local Docker quickstart: HTTP only, SQLite volume, no TLS, required random `SECRET_KEY` |
| `scripts/install.ps1`, `scripts/install.sh` | Transparent, auditable, idempotent local installers |
| `scripts/quickstart.ps1`, `scripts/quickstart.sh` | Companion launchers for the quickstart compose |
| `backend/tests/test_dx_v061.py` | 24 regression tests for the DX guarantees |
| `docs/releases/v0.6.1/*` | This evidence pack |

## 2. Files modified

| File | Change |
|---|---|
| `backend/cli.py` | `CLI_VERSION=0.6.1`; `_cli_database_url` → `app.paths`; `_init_local_sqlite` → in-process bootstrap; `health` and `status` schema-gated; `doctor` rewritten (states + actionable next steps, no tracebacks); new `setup` and `demo` commands |
| `backend/app/config.py` | Local-mode and default URL resolution via `app.paths`; driver-aware default (falls back to local SQLite when no PostgreSQL driver) |
| `backend/app/main.py` | `_bootstrap_schema()` now calls `app.db_bootstrap.bootstrap_schema(engine)` (unified, additive) |
| `backend/app/services/capability_readiness.py` | `simulated` provider is keyless/ready; explicit reason text |
| `backend/app/services/llm.py` | `get_config`: `LLM_PROVIDER=simulated` is an explicit profile that overrides per-agent providers; `simulated` defaults; `run_agent` reports `simulated` provenance |
| `backend/app/services/llm_harness/harness.py` | Registers `simulated` adapter; `KEYLESS_PROVIDERS = {ollama, simulated}` |
| `backend/app/adapters/generic.py` | Marks `DispatchResult.simulated=True` when the provider is simulated (provenance) |
| `backend/app/modules/leadhunter/embeddings.py` | `numpy` optional; `embeddings_enabled()` false without it |
| `backend/app/services/webmcp/__init__.py` | `demo_app` (fastapi) lazy import — core CLI install works without `web` extra |
| `backend/scripts/seed_agents.py` | Thin wrapper over `builtin_agents.seed_builtin_agents` |
| `backend/pyproject.toml` | Version 0.6.1; `packages.find include=["app*"]`; extras `web/agents/worker/dev/all`; core deps slimmed |
| `backend/tests/test_cli.py` | Relative SQLite resolution test updated to the new documented semantics |
| `docker-compose.yml`, `docker-compose.dev.yml` | Repaired redaction-damaged interpolation lines |
| `.github/workflows/ci.yml` | New `cli-clean-install` job: matrix Windows/Ubuntu/macOS, Python 3.11, wheel-only clean venv smoke test + negative cases |

## 3. Architecture decisions

1. **One bootstrap, three entry points.** CLI (`conciencia setup --local`), API lifespan (`app.main`) and Docker (quickstart compose runs `bootstrap_database()`) all call `app.db_bootstrap`. No bootstrap logic remains in `main.py`.
2. **Migration strategy is explicit, not magically stamped.**
   - PostgreSQL (production/self-hosted): Alembic remains authoritative. `bootstrap_schema` only runs `create_all` + additive `sync_schema` (pre-existing API behaviour) and never writes `alembic_version`.
   - SQLite (local profile): schema is materialized from SQLAlchemy metadata. Alembic revisions are **not** stamped because the existing revisions are PostgreSQL-specific and no equivalence proof exists. The marker `settings.CONCIENCIA_BOOTSTRAP = "sqlite-metadata-v1"` is provenance, not an Alembic stamp.
3. **Simulated runtime is an explicit, honest mode.** `LLM_PROVIDER=simulated` selects a keyless offline provider; results carry `simulated: true`; cost is always `$0`; `provider_readiness("simulated")` reports `ready` with reason "sin llamadas externas, costo $0". Governance controls (approval gate, budget reservation, audit events) still execute unchanged.
4. **Data outside the repo for distributed installs.** `$CONCIENCIA_HOME` (default `~/.conciencia`) holds `data/conciencia.db` and `config.json`; existing repo workspaces are unaffected because `DATABASE_URL` still wins.
5. **Core CLI must not need the web/agents stacks.** Imports that pulled fastapi/numpy/jose into the CLI path were made optional.

## 4. Commands added (real, verified)

```text
conciencia setup --local [--db URL] [--no-simulated] [--json]
conciencia demo [--actor USER] [--json]
conciencia doctor [--json]          # states: READY / DEGRADED / NOT_INITIALIZED / BLOCKED
conciencia health [--json]          # schema-gated
conciencia status [--json]          # schema-gated
conciencia --version                # prints "conciencia 0.6.1"
```

### Exit codes (documented contract)

| Command | 0 | 1 | 2 |
|---|---|---|---|
| `doctor` | READY / DEGRADED | NOT_INITIALIZED, BLOCKED (human output; `--json` returns 0 with the state in the payload) | — |
| `setup` | ok | — | bootstrap failed (blocked) |
| `demo` | mission completed | not initialized / missing actor / mission failed | — |
| `health`, `status` | always (state is in the payload) | — | — |

## 5. Governance preservation

- No governance module was rewritten. `approval_service`, `budget_service`, `authorization_service`, `execution_service`, `workflow_engine` contracts untouched.
- `conciencia demo` goes through `mission_service.create_mission → plan_mission → run_mission → approval_service.approve_gate` — the same fail-closed path as production; approvals require an approver-role actor (`admin`, role `ceo` in the local profile).
- The simulated provider is additive: real providers are untouched and `provider_readiness` semantics for them are unchanged (`test_capability_readiness.py` still green).
- SQLite local profile is explicitly **not** claimed equivalent to PostgreSQL for concurrency/locking guarantees; G1–G4 PostgreSQL suites remain separate and skipped without `GOV_TEST_DATABASE_URL`.

## 6. Rollback strategy

- All changes live on `release/v0.6.1-developer-experience`; rollback = do not merge, or `git revert <range>`.
- No data migration, no destructive DDL, no secret rotation, no infrastructure change.
- The only behavioural change affecting existing workspaces is DX-004 (relative SQLite URL base). Absolute URLs and PostgreSQL URLs are unchanged.
- Config precedence added `$CONCIENCIA_HOME/config.json`; removing that file restores prior behaviour.

## 7. Known limitations

- `conciencia` is only on `PATH` inside an activated venv (no global PATH mutation by design).
- Docker quickstart was validated statically (YAML/claims) — not executed on this host (Docker Desktop off).
- Published artifacts (PyPI, GitHub Release, Docker image) were prepared but **not published**.
- `alembic/` migrations and `scripts/` are not packaged into the wheel (sdist/Repo/Docker only) — see RELEASE_READINESS.
- `email-validator` pin and the LangChain version audit were left untouched (DX-009 partial).
- `entrypoint.sh` still ignores agent-seed failures (`|| true`).
