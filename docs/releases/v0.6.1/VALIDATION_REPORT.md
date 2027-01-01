# Validation Report — v0.6.1 (Release Validation & Distribution Readiness)

> **UPDATE (final closure):** this report describes round 1. All open items were closed in round 2 —
> see `FINAL_RELEASE_CLOSURE.md` (CI all green incl. `backend`, `frontend`, `docker-quickstart-smoke`,
> `release-artifacts`; sdist audit; wheel built from sdist; root causes: conftest `mkdir(parents=True)`
> and missing frontend ESLint config).

Date: 2027-01-01 · Branch: `release/v0.6.1-developer-experience` (pushed) · Draft PR: https://github.com/juanesscobar/conciencia/pull/4 (base `v2-refactor`)

## 1. GitHub Actions (real CI)

Run for commit `f4f0011` (CI run `53163222707`, https://github.com/juanesscobar/conciencia/actions/runs/53163222707):

| Job | Result | Notes |
|---|---|---|
| `cli-clean-install (ubuntu-latest, 3.11)` | ✅ success | clean venv, wheel-only, space-path, negative cases, simulated demo |
| `cli-clean-install (windows-latest, 3.11)` | ✅ success | same |
| `cli-clean-install (macos-latest, 3.11)` | ✅ success | same (real macOS runner) |
| `backend` (ubuntu + Postgres service, `pytest tests/`) | ❌ failure at `Run tests` (exit 4) | **pre-existing on the canonical branch** |
| `frontend` (`npm run lint`) | ❌ failure (exit 2) | **pre-existing on the canonical branch** |

Evidence the two failures are pre-existing: canonical branch `v2-refactor` CI run `36756944685` (2026-09-30) fails in the
same two jobs / same steps (`backend` → `Run tests`, `frontend` → `Lint`); the branch had 91 runs, all failing.
They are **not regressions** of this release. Local equivalent of the backend job (Windows, `.venv311`, full suite)
is green: see §4. An attempt was made to reproduce the CI `backend` job in an isolated CI-like venv; the exact
upstream cause of exit code 4 was not reproduced locally (documented as pending, see §7).

Note: the repository was renamed upstream — the GitHub slug `juanesscobar/mission-control` now redirects to
`juanesscobar/conciencia`. PR/run URLs live under `/conciencia/`.

## 2. PostgreSQL governance suites G1–G4

Environment: **embedded PostgreSQL 16.2** (`pgserver`) started in an isolated venv on 127.0.0.1, disposable database
`mc_gov_test` (nothing external, nothing shared, deleted after the run).

```
GOV_TEST_DATABASE_URL=postgresql://...@127.0.0.1:<port>/mc_gov_test
python -m pytest tests/test_governance_g1_pg.py tests/test_governance_g2_pg.py \
                 tests/test_governance_g3_pg.py tests/test_governance_g4_pg.py -q
-> 66 passed, 22 warnings in 223.39s
```

These are the real concurrency/locking/transactional guarantees (budget reservations, action authorization,
execution outbox/leases/fencing, approvals) that SQLite cannot validate. **All 66 passed on PostgreSQL.**

## 3. Docker Quickstart

**Blocked in this environment**: Docker Desktop engine is not running (`dockerDesktopLinuxEngine` pipe missing);
virtualization is disabled on this host. Not executed → cannot be counted as evidence (gate D item open).
Static validation: `docker-compose.yml` interpolation repaired; `docker-compose.quickstart.yml` present and
asserted by tests (`test_dx_v061.py`); `scripts/quickstart.{ps1,sh}` generate a random `SECRET_KEY`.
Required next step: run `scripts/quickstart.ps1` (or `.sh`) on a host with Docker and record healthcheck/UI/API.

## 4. Local regression suite

- Full suite on the release branch (Windows 11, Python 3.11.3, `.venv311`): **508 passed, 4 skipped, 0 failed** (238.97 s). The 4 skipped are the PG suites when run without `GOV_TEST_DATABASE_URL`.

## 5. Wheel audit (`scripts/audit_wheel.py`)

```
wheel: conciencia_platform-0.6.1-py3-none-any.whl (416905 bytes, 210 files)
declared core deps: 11 | extras: {dev:2, web:11, agents:5, worker:3, all:5}
optional imports (try/except guarded): anthropic, numpy, openai, psycopg2, pydantic, redis, sqlalchemy
third-party imports not in core deps: aiohttp, apscheduler, celery, cryptography, fastapi, fpdf, jose, uvicorn
... of which not declared in ANY extra: []
clean: no findings
```

- Secrets: none. The only `url_with_credentials` hit is the documented dev default in `app/config.py`
  (`missioncontrol` / placeholder, same value as `docker-compose.dev.yml`), allowlisted as a dev default.
- Private data: none (no `.env`, no `.db`, no tokens, no logs, no certificates).
- Unnecessary code: no `tests/`, `docs/`, `frontend/`, `alembic/`, `scripts/` in the wheel (210 files = 204 `app/*` + `cli.py` + dist-info).
- Undeclared dependencies: fixed — `aiohttp` + `fpdf2` added to `web` extra, `anthropic` added to `agents` extra; `python-jose[cryptography]` covers `cryptography`.

### What is NOT in the wheel (and what that means)

| Missing from wheel | Affected functionality | Status |
|---|---|---|
| `alembic/` + `alembic.ini` + `migrate.py` | Schema migrations on PostgreSQL (self-hosted production) | Only in repo / Docker image; the wheel bootstraps metadata (`create_all` + additive `sync_schema`); this is **not** a replacement for Alembic on existing PG deployments |
| `scripts/` (`seed.py`, `seed_local_admin.py`, `sync_tracking_kv.py`, `benchmark_*`) | Demo data seed, ops scripts | Repo/Docker only; local admin is created by `setup --local` (built into the app package) |
| `frontend/` | Web UI | Separate build (npm) / Docker; core CLI does not need it |
| optional extras (`web`, `agents`, `worker`) | FastAPI API, LangChain/OpenAI agents, Celery/Apscheduler workers | Correctly refused with a clear `ModuleNotFoundError` unless installed via `pip install "conciencia-platform[web,agents,worker]"` |

### Capability communication for the core install

- `conciencia doctor` reports `embeddings: disabled` when `numpy` is absent (no crash); `health`/`doctor` show the
  simulated provider as ready (`$0`, no external calls).
- API/web routes are not importable without the `web` extra — by design; the error is a plain ModuleNotFoundError,
  documented in this report; the CLI prints `conciencia setup --local` guidance instead of tracebacks.

## 6. Independent benchmark (T0 → T4)

See `CLEAN_INSTALL_BENCHMARK.md`. Summary (Windows 11, Python 3.11.3, wheel-only, outside repo):

| Segment | Cold | Cached |
|---|---|---|
| T0→T1 install (venv + wheel + deps from network) | 127.51 s | 120.17 s |
| T1→T2 `setup --local` | 6.06 s | 8.15 s |
| T2→T3 `doctor` READY | 3.44 s | 4.88 s |
| T3→T4 `demo` completed | 4.97 s | 4.59 s |
| **Total T0→T4** | **141.98 s** | **137.79 s** |

The previously reported `12.24 s` was **T1→T4 only** (setup + doctor + demo), **not** the total installation time.

## 7. Pending findings closed in this round (P1)

- **DX-009**: `email-validator==2.1.0` was **yanked** on PyPI → bumped to `2.4.0` in `requirements.txt` and verified
  with pydantic 2.10.4 (`EmailStr` import/validation OK). Reproducible core resolution: `backend/requirements-core.lock`
  (26 pinned packages, generated from the clean venv installing the 0.6.1 wheel). Use: `pip install -c requirements-core.lock conciencia-platform==0.6.1`.
- **DX-011**: `backend/entrypoint.sh` no longer silences agent-seed failures (`|| true` removed, `set -euo pipefail`),
  so a broken seed aborts production startup instead of continuing silently.
- **DX-012**: `docs/DEVELOPMENT.md` documents the UTF-8/PowerShell decoding issue (`chcp 65001`,
  `[Console]::OutputEncoding`, `-Encoding UTF8`, do not re-save mis-decoded views).
- **Version coherence**: CLI `0.6.1`, pyproject `0.6.1`, API `FastAPI(version=package metadata → 0.6.1)` (was `2.0.0-alpha`), frontend `package.json` `0.6.1`, README badge `0.6.1`, CHANGELOG `[0.6.1]`.
- **Licenses**: `LICENSES_CORE.md` (28 packages in the core venv; all permissive-family; 0 GPL/AGPL flagged). Repo LICENSE: MIT.
- **PyPI name**: `conciencia-platform` → 404 (not registered/available at check time); `conciencia` → 404. Ownership must be claimed by the owner account before publishing.

## 8. Distribution artifacts prepared (NOT published)

In `backend/dist/` (gitignored, rebuild with `python -m build` from `backend/`):
- `conciencia_platform-0.6.1-py3-none-any.whl` (417 061 bytes)
- `conciencia_platform-0.6.1.tar.gz` (sdist, 417 213 bytes)
- `sbom-core.cdx.json` (CycloneDX 1.5, 27 components)
- `SHA256SUMS.txt` (sha256 of the three files above)

Workflows prepared (not executed for publishing):
- `.github/workflows/publish.yml` — build + clean-venv verify + SBOM + checksums + wheel audit; PyPI **Trusted Publishing (OIDC)**; SLSA build provenance attestation (`actions/attest-build-provenance@v2`); draft GitHub Release with artifacts; Docker image build with versioned tags (not pushed). Dry-run by default (`workflow_dispatch` input `dry_run: true`); publication requires `PUBLISH_ENABLED`/env approval + PyPI trusted publisher configured for `publish.yml` / environment `pypi`.
- Release notes EN + ES: `RELEASE_NOTES.md`, `RELEASE_NOTES.es.md`.
- Landing quickstart patch for conciencia.software: `QUICKSTART_LANDING_PATCH.md`.

## 9. Risks / open items before GO

1. Docker quickstart not executed (blocked by host without Docker) — **gate D open**.
2. `backend` CI job (pytest exit 4) and `frontend` lint fail on the canonical branch too — pre-existing; needs a separate fix or a decision to exclude; not caused by this release.
3. PyPI trusted publisher and repository environments (`pypi`, `release`) not configured yet (owner action).
4. `alembic/` migrations not packaged in wheel (documented; acceptable for RC; decide for 0.6.2).
5. Original Windows machine (Python 3.11.9, spaces in user path) retest still pending: `WINDOWS_RETEST.md`.

## 10. Recommendation

**GO for draft-PR review; NO-GO for public release yet.**

Rationale: gates A–C are green with evidence (local suite 508 passed, PG G1–G4 66 passed, CI clean-install matrix
green on Ubuntu/Windows/macOS, wheel audit clean, benchmark measured). Gate D has one missing evidence item
(Docker quickstart execution) and gate E depends on the owner configuring Trusted Publishing. Both are external
actions outside this authorization. Recommendation: **NO-GO until Docker quickstart is executed on a Docker-capable
host and the owner approves publication** (then GO).

## 11. Exact instructions for the owner's manual validation

See `WINDOWS_RETEST.md` (updated for Python 3.11.9, new directory, new venv, preserving the previous installation).
Short version on a machine with Docker:

```powershell
git clone https://github.com/juanesscobar/mission-control.git conciencia-v061
cd conciencia-v061
git checkout release/v0.6.1-developer-experience
pwsh -File scripts\quickstart.ps1      # Docker quickstart (HTTP, no TLS, random SECRET_KEY)
# open http://localhost:8080 and http://localhost:8000/docs
```
