# Test Evidence — v0.6.1

All commands were executed on the worktree `tmp/v061-dx` (branch `release/v0.6.1-developer-experience`), Windows 11 x64, Python 3.11.3 unless stated otherwise.

## 1. Baseline (before any change, HEAD `6304111`)

```
cd tmp/v061-dx/backend
python -m pytest tests -q --no-header -p no:cacheprovider
-> 484 passed, 4 skipped, 24 warnings in 192.55s
```

## 2. After the implementation

```
cd tmp/v061-dx/backend
python -m pytest tests -q --no-header -p no:cacheprovider
-> 508 passed, 4 skipped, 24 warnings in 238.97s (wall 255 s)
```

- **+24 tests** = `backend/tests/test_dx_v061.py`.
- 4 skipped = `test_governance_g{1..4}_pg.py` (require `GOV_TEST_DATABASE_URL`; PostgreSQL-only, unrelated to this change).
- 0 failed, 0 errors. `test_capability_readiness.py` (blocked/ready vocabulary) remains green.

## 3. New regression tests (`tests/test_dx_v061.py`, 24 passed)

| Group | Tests |
|---|---|
| Path resolution (DX-004) | relative path base dir, Windows drive preserved, spaces + unicode, `:memory:` untouched, precedence `DATABASE_URL` > local mode, local mode → `$CONCIENCIA_HOME/data/conciencia.db` |
| Bootstrap (DX-006) | empty SQLite creates schema; idempotent + preserves rows + no duplicate agents; simulated provider configured without keys; local admin created once with random password; actionable error on unwritable path |
| Doctor/status/health (DX-005/007) | no crash on empty DB; JSON + human output; `execution` check is `not_initialized` and `runtimes == []`; `status`/`health` report `NOT_INITIALIZED`; stable `health --json` keys |
| `setup --local` CLI | creates workspace, is idempotent (0 created tables on rerun), human output has `[OK] Database` and `conciencia doctor` |
| Simulated provider | keyless `ready`, simulated profile overrides agent provider, harness call is offline and cost `0.0` |
| `conciencia demo` | requires initialized workspace (exit 1 + next step, no traceback); end-to-end `completed`, 1 approval, `simulated_steps >= 1`, cost `0`, audit events > 0 |
| Packaging/compose hygiene | `pyproject` 0.6.1 ships `app*`; `docker-compose.yml` has no `***` and interpolates env vars; quickstart compose requires `SECRET_KEY` and has no TLS |

## 4. Real execution evidence (clean venv, wheel-only install)

Wheel: `conciencia_platform-0.6.1-py3-none-any.whl` (416 872 bytes, 210 files, 204 `app/*`).

```text
conciencia.exe --version                  -> conciencia 0.6.1
conciencia.exe setup --local              -> [OK] Database / Schema 40 tablas (40 creadas) / Runtime provider simulado /
                                             Agents 11 creados / Local admin usuario 'admin' (rol ceo) -> exit 0
conciencia.exe setup --local (2nd run)    -> Schema 40 tablas (0 creadas) / Agents 0 creados, 11 actualizados -> exit 0
conciencia.exe doctor                     -> Overall: READY  (state: READY) -> exit 0
conciencia.exe doctor (empty home, s/db)  -> NOT_INITIALIZED + next step, no traceback -> exit 1 (expected)
conciencia.exe demo --json                -> ok=True, mission completed, approvals_processed=1,
                                             simulated_steps=2, cost_usd.total=0.0, audit_events=5 -> exit 0
```

Executed from `%TEMP%\conciencia test home` (directory name **with spaces**) with `CONCIENCIA_HOME` pointing to another path with spaces.

## 5. Negative cases (documented contract)

| Case | Behaviour | Verified |
|---|---|---|
| DB file does not exist | creates empty file, reports `NOT_INITIALIZED`, next step `conciencia setup --local` | ✅ (clean venv) |
| DB exists but empty (no tables) | `NOT_INITIALIZED`, no query against missing tables | ✅ (test) |
| DB partially initialized | `BLOCKED` with missing table names | ✅ (unit: `schema_status` logic) |
| Path with spaces | setup/doctor/demo OK | ✅ (real run) |
| Unicode path | resolver unit test | ✅ (unit) |
| Directory without permissions / unwritable path | `bootstrap_database` returns `ok=False` + actionable `error`, CLI exit 2 | ✅ (unit) |
| API keys absent | demo runs simulated, $0, no external call | ✅ (clean venv, unit) |
| External runtime not installed / disabled | `disabled` + detected, not an error | ✅ (existing `test_capability_readiness.py`) |
| Repeated `setup` | idempotent, no duplicates, data preserved | ✅ (unit + real run) |
| Existing data preserved | seeded mission survived rerun | ✅ (unit) |
| Unauthorized execution / approval without approver actor | fail-closed (`AuthorizationError`), unchanged by this release | ✅ (existing governance tests) |
| Budget insufficient | fail-closed via `budget_service`, unchanged | ✅ (existing tests) |
| Failure during initialization | `setup` exit 2 with message, no partial "ok" | ✅ (unit) |

## 6. Not verified in this environment (explicit)

- Real `docker compose up` (production or quickstart): Docker Desktop not operational on this host → compose changes validated statically only (YAML + tests).
- Ubuntu / macOS real execution: CI job `cli-clean-install` created with a real OS matrix, not executed here.
- Original Windows machine `C:\Users\<user> juan\mission-control`: guide provided in `WINDOWS_RETEST.md`.
- Published artifacts (PyPI/GitHub Release/Docker image): intentionally not published (authorization).
- PostgreSQL governance suites: skipped without `GOV_TEST_DATABASE_URL` (unchanged from baseline).
