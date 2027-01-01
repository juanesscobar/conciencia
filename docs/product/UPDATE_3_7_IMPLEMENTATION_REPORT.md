# Update 3.7 — Implementation Report (From Local Intelligence to Connected Workspace)

Status legend: [E] implemented+tested · [O] owner/staging action required · [D] design only (exists elsewhere)

## P0 — Release & Distribution

- PR #4 integrated in v2-refactor (`1b4890c`); feat branch reconciled earlier (`cd39556`), v2-refactor is an ancestor of the branch. [E]
- PR #5 base retarget (release/v0.6.1-developer-experience → v2-refactor): needs GitHub API; session token returns 401 → **owner action** (web UI). Local diff check: `git diff origin/v2-refactor...HEAD --stat`. [O]
- CI of `6f0df0b`: push triggered run (feat/** trigger); API verification blocked by 401. [O]
- Trusted Publishing config + v0.6.1 publication: guide ready (`docs/releases/v0.6.1/PYPI_TRUSTED_PUBLISHING_GUIDE.md`); not published. Install docs unchanged until release verified. [O]

## P1 — Manifest v2 Reliability [E]

- Fixed `KeyError` printing export summary when `--sections` excludes projects/workspaces (`.get(..., [])`).
- Export declares limits/truncations: `meta.export_limits` + `meta.truncated`; `harnesses` included (last 100).
- **Real import** of `agents`, `workflows`, `harnesses`, `missions`, `deliverables`, `schedules`:
  - imported missions never auto-runnable (running/planned/waiting_approval → `draft`; `budget={}`, `approval_policy={}`);
  - imported schedules arrive `enabled=False, paused=True` until explicit consent;
  - authorizations/budget reservations are not part of the manifest;
  - idempotent by name/title; preview lists `{new, existing}` conflicts per section.
- Tests: `tests/test_update37.py` (export sections, meta limits, real import + safety, idempotency).

## P2 — Digital Work Recovery [E]

`backup_service` upgraded: atomic writes (tmp + replace), unique names, `--portable` (strips secret settings and
`local_devices` device identity — never copy device identity across machines), `--include-reports` (copies
`$CONCIENCIA_HOME/reports/*.json` with sha256 list), `--passphrase` encryption (Fernet/AES + PBKDF2-HMAC-SHA256,
`cryptography` package required), verify (sha256 + integrity_check + core tables; works on encrypted backups with
passphrase), restore preview/apply with verification-first + automatic safety backup. Tests: portable strip,
encrypted verify/restore, tamper detection (update36).

## P6 — Deterministic Mission Execution [E]

`workspace.audit` integrated into the canonical flow: `MISSION_TYPES += "workspace-audit"`, registry entry
`workspace-audit` with step `deterministic: workspace.audit`, and a deterministic branch in
`workflow_engine._run_step` (no agent matching, no LLM, cost 0.0, `simulated: false`). CLI `conciencia workspace audit
[--json]` → Mission → plan → MissionRun → Deliverable (FINAL, external_id=digest) + evidence_ids link.
Test: `test_workspace_audit_mission_deterministic` (mission completed, deliverable exists).

## P3–P5 — Connect enrollment / Hub dashboard / MCP gateway (staging) — [O] BLOCKED

Require staging access to `ai.conciencia.software` (auth endpoints, DB), deployment of a dashboard page and a public
HTTPS endpoint with OAuth. Not performed: no credentials/staging access in this environment and no deploy
authorised. Designs already exist: `CONNECT_ENROLLMENT_REPORT.md`, `WORKSPACE_HUB_INTEGRATION_REPORT.md`,
`MCP_GATEWAY_INTEROPERABILITY_REPORT.md`. Local counterparts (device identity, uid/policy, sync preview, read-only
STDIO MCP validated with the official SDK) remain functional.

## Tests

New `tests/test_update37.py` (6). Targeted run includes update37/36/35, connect_scheduler, workspace_manifest,
shell_router, workspace_p0 — see commit message for the result count. G1–G4 untouched.
