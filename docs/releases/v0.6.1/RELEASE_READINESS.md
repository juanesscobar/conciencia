# Release Readiness — v0.6.1 (Developer Experience, Distribution & Cross-Platform Reliability)

## Gate status

| Gate | Scope | Status | Evidence |
|---|---|---|---|
| **A — Baseline** | Inventory, reproduction, architecture, baseline tests | ✅ Done | `BASELINE.md` (484 passed / 4 skipped, 192.55 s) |
| **B — Core DX** | Bootstrap, config/paths, SQLite, diagnostics, security | ✅ Done | `app/paths.py`, `app/db_bootstrap.py`, CLI `setup`/`doctor`/`health`/`status`; 24 tests; real run on Windows |
| **C — First Mission** | Simulated mission end-to-end, persistence, approvals, traceability, costs | ✅ Done (SQLite, simulated) | `conciencia demo`: completed, 1 approval, `simulated_steps=2`, cost $0, audit events |
| **D — Distribution** | Wheel, installers, Docker quickstart, deps, docs | ✅ Closed (round 2) — see `FINAL_RELEASE_CLOSURE.md` | Wheel builds and installs clean (407 KB, `app*` included); installers + quickstart compose + README/CHANGELOG updated; **not published**; Docker not executed; Linux/macOS pending CI |
| **E — Release Candidate** | Regression tests, cross-platform CI, evidence, release prep | ✅ Closed (round 2) — see `FINAL_RELEASE_CLOSURE.md` | 508 passed / 4 skipped / 0 failed; CI matrix prepared; evidence pack complete; no push / no publish |

## Acceptance metrics

| Metric | Result |
|---|---|
| Time to First Mission (clean wheel venv, Windows) | **12.24 s** (setup 5.06 + doctor 3.19 + demo 3.99) — target < 5 min ✅ |
| Commands to first mission | 4 (clone, install script, activate, `demo`) |
| API keys required | 0 |
| External execution calls in demo | 0 |
| Real cost in demo | $0.00 |
| Virtualization / Docker / WSL required (Profile A) | no |
| Uncontrolled tracebacks in documented negative cases | 0 |
| Governance regressions | 0 (governance modules untouched; existing suites green) |
| Secrets in public artifacts | none (test asserts no `***` placeholders / no static secrets; local admin password is random & single-use) |
| Tests | 508 passed, 4 skipped (PG-only), 0 failed |
| Platforms really executed | Windows 11 x64, Python 3.11.3 |
| Platforms pending | Ubuntu, macOS (CI job ready), original Windows host |

## Release-blocking items before making v0.6.1 public

1. **Push the branch and run CI** on the real OS matrix (`cli-clean-install`), including the PostgreSQL `backend` job.
2. **Docker quickstart smoke**: run `scripts/quickstart.ps1` on a host with Docker, verify `http://localhost:8080` and `http://localhost:8000/docs`; fix the healthcheck command if the slim image's shell quoting differs.
3. **Original Windows host retest** using `WINDOWS_RETEST.md` and fill the benchmark column.
4. **Publish decision**: PyPI (`conciencia-platform==0.6.1`), GitHub Release, Docker image — all require explicit owner approval; none were published.
5. **Packaging gaps to close or accept**:
   - `alembic/` and `scripts/` are not in the wheel (they live in the repo / sdist / Docker image). Either add `MANIFEST.in` + `data-files` or document "migrations ship with the repo".
   - Consider `hatch`/`uv` lock or `requirements.lock` for reproducible resolution (DX-009 partial).
6. **DX-011 follow-ups**: `entrypoint.sh` still runs `seed_agents.py || true`; decide whether agent-seed failure should abort production startup.

## Risks

| Risk | Level | Mitigation |
|---|---|---|
| `LLM_PROVIDER=simulated` overriding per-agent providers could surprise someone who set it accidentally | Low | Only set by `setup --local` when no provider exists; documented; removable via `conciencia config` / env |
| Relative SQLite URLs now resolve against CWD (behaviour change) | Low | Documented precedence in `app/paths.py`; absolute URLs and PostgreSQL unaffected; unit tests updated |
| SQLite local profile mistaken for production-grade concurrency | Low | Explicitly documented; G1–G4 PG suites untouched and skipped without PG URL |
| Quickstart compose healthcheck shell quoting on Alpine | Low | Pending Docker execution (item 2 above) |
| Core dependency additions (`passlib[bcrypt]`) | Low | Already pinned in `requirements.txt`; `pip check` clean |

## Authorization status

- Local implementation, local commits, tests, wheel build: **authorized and done**.
- Push, merge, PyPI publish, Docker image publish, deploy: **NOT done — require explicit approval**.
