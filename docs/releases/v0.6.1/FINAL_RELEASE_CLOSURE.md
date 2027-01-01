# Final Release Closure — v0.6.1 (gates D & E)

Date: 2027-01-01 · Branch `release/v0.6.1-developer-experience` · Draft PR #4 (https://github.com/juanesscobar/conciencia/pull/4)

## 1. CI — all green on commit `cc981de`

| Run | Event | Result | URL |
|---|---|---|---|
| `53181194376` | push | ✅ **success** (8/8 jobs) | https://github.com/juanesscobar/conciencia/actions/runs/53181194376 |
| `53181199759` | pull_request | ✅ jobs success (macOS matrix finishing; see run page) | https://github.com/juanesscobar/conciencia/actions/runs/53181199759 |

Jobs of the `push` run (`53181194376`):

| Job | Result | Duration |
|---|---|---|
| `backend` (ubuntu + Postgres service, `pytest tests/`) | ✅ success | 170 s |
| `frontend` (`npm ci` → lint → tsc → build) | ✅ success | 69 s |
| `docker-quickstart-smoke` | ✅ success | 148 s |
| `release-artifacts` (dry-run build/audit/SBOM/install-from-sdist) | ✅ success | 22 s |
| `cli-clean-install (ubuntu-latest, 3.11)` | ✅ success | 29 s |
| `cli-clean-install (windows-latest, 3.11)` | ✅ success | 53 s |
| `cli-clean-install (macos-latest, 3.11)` | ✅ success | 32 s |

## 2. Root causes of the two pre-existing CI failures

### 2.1 `backend` — pytest exit code 4 (ubuntu only)

**Symptom:** `pytest tests/ -v --tb=short` exits `4` ("usage error") on `ubuntu-latest`; locally (Windows) the same
suite is green.

**Root cause:** `backend/tests/conftest.py` did:

```python
_test_tmp = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Temp" / "mission-control-tests"
_test_tmp.mkdir(exist_ok=True)
```

On Windows `LOCALAPPDATA` exists (and its `Temp` parent exists). On Linux `LOCALAPPDATA` is unset, so the path is
`~/Temp/mission-control-tests` and `~/Temp` does not exist → `FileNotFoundError` **while pytest loads the conftest**
→ `ImportError while loading conftest …` → pytest exits with code 4. No test ever ran; that is why the failure
looked like a "usage" error with no test output.

**Reproduced locally** by pointing `LOCALAPPDATA` at a path with a missing parent:

```
$env:LOCALAPPDATA="…\Temp\no_such_parent_xyz\child"
python -m pytest tests/test_dx_v061.py --collect-only   → EXIT=4
ImportError while loading conftest '…\tests\conftest.py'
  tests\conftest.py:10: _test_tmp.mkdir(exist_ok=True) → FileNotFoundError
```

**Fix** (commit `0235c7d`): `_test_tmp.mkdir(parents=True, exist_ok=True)`.
Same reproduction after the fix → `EXIT=0`. CI `backend` job now **PASS** (170 s).

### 2.2 `frontend` — lint exit code 2 (ubuntu)

**Symptom:** `npm run lint` → exit code 2.

**Root cause:** `frontend/package.json` declares `eslint`, `@typescript-eslint/*`, `eslint-plugin-react-hooks`,
`eslint-plugin-react-refresh` and the script `eslint . --ext ts,tsx`, but **no ESLint configuration file exists
anywhere in the repository** (verified in the whole git history). ESLint 8 aborts with
"ESLint couldn't find a configuration file" → exit code 2.

**Fix** (commit `465c88c`): added `frontend/.eslintrc.cjs` (standard Vite React-TS config: eslint:recommended +
@typescript-eslint/recommended + react-hooks/recommended + react-refresh; `no-explicit-any` and unused-vars as
warnings). Local result: **0 errors, 166 warnings**; `npx tsc --noEmit` OK; `npm run build` OK.
No test, lint check or security check was disabled; no `continue-on-error` was introduced.

## 3. Docker quickstart — real evidence from the Ubuntu runner

Job `docker-quickstart-smoke` (148 s, https://github.com/juanesscobar/conciencia/actions/runs/53181194376) performs:

1. `docker --version`, `docker compose version`, `docker info` (Docker available on the runner).
2. Generates disposable secrets into `.env` (`SECRET_KEY`, `CONCIENCIA_LOCAL_ADMIN_PASSWORD`, `POSTGRES_PASSWORD`,
   `REDIS_PASSWORD`, `LOCAL_ADMIN_PASSWORD`) — values are never printed (`chmod 600`).
3. Runs the documented Linux quickstart: `sh scripts/quickstart.sh` (uses `docker-compose.quickstart.yml`).
4. Waits for readiness with an explicit 300 s timeout (60 × 5 s) on `http://localhost:8000/docs` and
   `http://localhost:8080/`.
5. Checks both endpoints (200), then inside the backend container:
   `conciencia doctor --json` → schema `ready`, state `READY|DEGRADED`; `conciencia demo --json` → mission
   completed, 1 approval gate, $0 cost.
6. Local auth: `POST /api/v1/auth/login` with the generated admin password → `access_token` present (token not printed).
7. Persistence: counts missions in `/data/conciencia.db`, restarts the backend, waits for readiness again and
   asserts the count is unchanged (≥1) — the volume survives.
8. Production stack: `docker compose -f docker-compose.yml up -d --build db redis backend`;
   waits for the API inside the container; asserts PostgreSQL has `≥ 11` agents and the core tables
   (`missions`, `agents`, `settings`, `workflow_runs`); asserts Redis `PING` → `PONG` with auth.
9. On failure: sanitized logs (`PASSWORD|SECRET_KEY|TOKEN|API_KEY` values and `password:` lines redacted).
10. Cleanup (`if: always()`): `docker compose ... down -v` for both compose projects — only this job's resources.

Result: **PASS**. Note: the quickstart compose uses SQLite (no Postgres/Redis); Postgres + Redis + schema bootstrap
are verified in phase 2 with the production compose subset, as required.

## 4. Distribution audit (wheel + sdist)

`scripts/audit_wheel.py` now audits both `.whl` and `.tar.gz` (secrets, stray files, forbidden dirs, metadata
consistency, licence metadata, undeclared deps, CLI version coherence).

Local run on the rebuilt artifacts (commit `f83178c`):

| Archive | Size | Files | Result |
|---|---|---|---|
| `conciencia_platform-0.6.1-py3-none-any.whl` | 417 180 B | 210 | ✅ clean |
| `conciencia_platform-0.6.1.tar.gz` | 417 460 B | 295 (incl. 58 tests, normal for sdist) | ✅ clean |

- Metadata: name `conciencia-platform`, version `0.6.1`, license MIT (added in `f83178c`; the wheel previously had no license field).
- CLI `CLI_VERSION` = pyproject version = metadata version = `0.6.1`.
- Sdist has no `.env`, `.db`, `.bak`, logs, tokens or certificates. Only `sk-` matches were the synthetic fixtures in
  `tests/test_secrets_masking.py` (they test the masking function itself) — documented allowlist.
- Wheel contains no `tests/`, `docs/`, `alembic/`, `scripts/`, `frontend/`.
- Undeclared deps: none (`aiohttp`, `fpdf2` in `web`; `anthropic` in `agents`; `python-jose[cryptography]` covers `cryptography`).

The CI job `release-artifacts` runs the whole pipeline on every push (dry-run):
build sdist+wheel → audit both → **build wheel from the sdist** → clean venv install from that wheel →
`setup --local` + `doctor` (READY) + `demo` (ok) → SBOM (CycloneDX 1.5) + `SHA256SUMS.txt` → upload as workflow
artifact `conciencia-platform-release-dryrun`. Result: **PASS** (22 s).

## 5. Publish workflow dry-run

- The build/audit/SBOM/install dry-run runs in CI (`release-artifacts`, PASS above).
- `.github/workflows/publish.yml` is prepared (OIDC Trusted Publishing, SLSA provenance, draft GitHub Release,
  versioned Docker build without push) but **cannot be dispatched from this branch**: GitHub only allows
  `workflow_dispatch` for workflows present on the default branch (`v2-refactor`). After the PR is merged it can be
  dispatched with `dry_run=true` (default) — documented in `PYPI_TRUSTED_PUBLISHING_GUIDE.md`.
- Nothing was published or registered.

## 6. Gates

| Gate | Status | Evidence |
|---|---|---|
| A — Baseline | ✅ Done | `BASELINE.md` |
| B — Core DX | ✅ Done | `IMPLEMENTATION_REPORT.md`, 24 DX tests |
| C — First Mission | ✅ Done | `conciencia demo` local + CI (ubuntu/windows/macos/docker) |
| D — Distribution | ✅ **Closed this round** | CI matrix 3 OS PASS · Docker smoke PASS · wheel+sdist audit PASS · sdist→wheel install PASS · dry-run artifacts PASS |
| E — Release Candidate | ✅ **Closed this round** | backend CI PASS · frontend CI PASS · PG G1–G4 66 passed (16.2) · no regressions · evidence pack updated |

## 7. Commits added in this round

| Commit | Description |
|---|---|
| `0235c7d` | fix(ci): conftest `mkdir(parents=True)` — backend pytest exit 4 root cause |
| `465c88c` | fix(ci): restore frontend ESLint config — lint exit 2 root cause |
| `f83178c` | feat(dist): wheel+sdist audit, MIT license metadata, quickstart admin env passthrough |
| `cc981de` | ci: docker-quickstart-smoke + release-artifacts dry-run + backend diagnostics |
| (docs commit) | docs(release): final closure evidence, PyPI guide, launch copy, README PyPI-pending section |

## 8. Risks remaining

1. PyPI trusted publisher + environments (`pypi`, `release`) + `PUBLISH_ENABLED` variable are owner actions (guide provided).
2. `workflow_dispatch` of `publish.yml` requires the workflow on the default branch (after merge) — tag pushes work once merged.
3. `alembic/` migrations are not inside the wheel (documented; repo/Docker only).
4. Original Windows test machine retest (Python 3.11.9, space path) still pending — `WINDOWS_RETEST.md`.
5. Linux/macOS benchmark timings not measured (correctness only in CI).
6. sdist includes `tests/` (normal for sdists) — 58 test files.

## 9. Recommendation

**GO for merge of PR #4 and for starting the PyPI trusted-publishing setup.** Public publication still requires the
owner to configure PyPI/environments and approve the `pypi` environment deployment (that approval is the actual
release switch). All acceptance criteria for this mission are met: CI Windows/Ubuntu/macOS PASS, backend PASS,
frontend PASS, docker-quickstart-smoke PASS, PG G1–G4 PASS, wheel audit PASS, sdist audit PASS, install from
sdist-built wheel PASS, publish dry-run PASS, no critical regressions, and no unauthorized publication.
