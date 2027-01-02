# Update 3.4 — Implementation Report (Release Closure & Connect Foundation)

Base: `feat/intelligent-workspace-p0` (from `c93bd79`/`4b3a947`, merged with release `56a93b6` → `745dd1d`, then `7024384`).
No merge, no tag, no publish; `PUBLISH_ENABLED` untouched (disabled).

## Fase A — Release closure

| Item | Result |
|---|---|
| Doc sanitization backported to `release/v0.6.1-developer-experience` | ✅ commit `c9577d8` pushed (8 IPs, 4 emails, 24 user paths, 1 "the owner" replacement; docs only — no v0.7 features) |
| PR #4 / #5 verification | ⚠ GitHub API 401 with session token (no auth changes); branch states verified via git (`release` tip `c9577d8`, `feat` tip as pushed below) |
| Version equivalence | Python/CLI/API/pyproject = **0.7.0b1**; frontend `package.json` = **0.7.0-beta.1** (npm semver equivalent of PEP 440 `0.7.0b1`; package-lock has no root version field to update) |
| CI / npm ci / build / audit / clean install | run on push of feat (`feat/**` trigger) — backend, frontend (npm ci+lint+tsc+build), docker smoke, release-artifacts (audit wheel+sdist, wheel-from-sdist, clean-venv install), cli-clean-install ubuntu/windows/macOS |
| `publish.yml` | reconciled from 56a93b6 in merge `745dd1d` (opt-in gate, tag+ancestry, wheel+sdist audit, sha256 verify, isolated `publish-dist/`); publication default off |

## Fase B — Conciencia Connect H0–H1 (implemented local slice)

- `LocalDevice` identity (`app/models/connect.py`, `app/services/device_identity.py`): random 32-byte device key (only its sha256 stored), fingerprint, created/revoked.
- `WorkspaceRoot.uid` (portable workspace identifier, uuid hex) + `policy` (`local-only` default | `connected` | `synchronized`); `conciencia workspace policy <ref> <state>`.
- Manifest v1 now exports `uid` + `policy` per workspace and preserves `uid` on import (policy always local-only on import).
- CLI implemented: `connect status`, `connect devices`, `connect logout` (local device revocation), `sync preview` (shows exactly what would be uploaded; `uploaded: false`, `remote: not_configured`). `connect login` is explicitly **not available** in this build (design only).
- No accounts, no endpoints, no remote sync created.

## Fase C — Workspace Hub

`WORKSPACE_HUB_INTEGRATION_PLAN.md`: audit of `ai.conciencia.software` (repo `conciencia-software`, branches main/controlplane-web) + incremental plan; local vertical slice is assembled from already-implemented commands (workspace add = registro; connect devices = dispositivos; workspace summary/inventory; mission list; workspace doctor; audit events); `hub dashboard` command proposed as next step; no production deploy.

## Fase D — Scheduler Foundation (implemented local deterministic slice)

`app/models/connect.py` (`Schedule`, `ScheduleRun`) + `app/services/scheduler_service.py` + CLI `schedule add|list|run|pause|resume|history|remove`.
Kind allowlist: `workspace.maintenance` (incremental scan + doctor + summary), `workspace.rescan`, `workspace.diagnose`.
Deterministic, no LLM, no network (`external_calls: 0`); detects modified files via incremental scan stats
(new/updated/removed); stores run history; pause blocks run; resume re-enables; remove cancels.
OS integration evaluated in `SCHEDULER_FOUNDATION.md` (Windows Task Scheduler / cron / launchd wrapper lines).

## Fase E — First User Activation

`FIRST_USER_ACTIVATION_REPORT.md`: full flow validated without Docker/API keys/account —
install → register folder → scan → search → diagnose → export → import in another env → schedule local update.

## Tests & evidence

- New `tests/test_connect_scheduler.py` (7): device identity lifecycle, workspace uid+policy, manifest uid/policy, connect CLI (status/devices/logout/login=not available), sync preview local-only, scheduler lifecycle (kind allowlist, run completed, incremental reuse, pause/resume/history/remove), schedule CLI run+history.
- Targeted run: **62 passed** (connect_scheduler 7 + workspace_manifest 4 + shell_router 16 + workspace_p0 16 + others) — 0 failed.
- No governance code touched (G1–G4 intact).

## GO / NO-GO por fase

| Fase | Recomendación |
|---|---|
| A — Release closure | **GO** para mergear PR #4 (v0.6.1) tras CI verde del SHA exacto validado (`c9577d8` en release + `56a93b6` hardening); tag/PyPI requieren aprobación explícita del owner |
| B — Connect H0–H1 | **GO** (local-only; sin cuentas ni red). Login remoto/sync real: NO-GO hasta Hub aprobado |
| C — Workspace Hub | **GO para diseño/vertical slice local**; NO-GO para deploy |
| D — Scheduler | **GO** para ejecución local determinista; operaciones con LLM/costos deben pasar por G1–G4 (no en este slice) |
| E — First user activation | **GO** (flujo completo verificado; fricción conocida: startup CLI ~2.4–3.4 s) |
