# Current Capability Matrix — Conciencia (baseline for Intelligent Workspace 2027)

Baseline: branch `feat/intelligent-workspace-p0` (from `86a11f5`, v0.6.1 RC) · 2027-01-01
Reference strategy: `CONCIENCIA_INTELLIGENT_WORKSPACE_2027.md`.

Legend: **✓ exists** (verified in code) · **~ partial** · **✗ absent**.

## A. Workspace / project layer

| Capability | Status | Where | Notes |
|---|---|---|---|
| Project registry (DB) | ~ | `app/models/project.py`, CLI `project list/inspect` | Exists but `init` never created a Project → `project list` stayed empty (fixed in P0) |
| Workspace root registry (authorized folders) | ✗ → **✓ P0** | `app/models/workspace.py`, `app/services/workspace_registry.py` | New: `workspace_roots` (explicit roots) |
| Per-project / per-client isolation | ~ | `Project` FK on missions/activities; new `WorkspaceRoot.project_id` | No multi-tenant ACL; isolation = explicit roots + DB scoping |
| `.conciencia/` project metadata | ✓ | CLI `init` (`project.yaml`, `context.md`) | Local files only |
| Workspace Home (read-only dashboard) | ✓ | `app/services/workspace_service.py::workspace_home` | Aggregates missions/projects/workforce |
| Root discovery / preview / exclusions | ✗ → **✓ P0** | `workspace_registry.scan_root` | Explicit `workspace add`; refuses home/drive roots |
| File inventory (files, size, lang, category) | ✗ → **✓ P0** | `workspace_artifacts` | Rebuildable derived index |
| Stack & runtime detection | ~ → **✓ P0** | `detect_stack`, `git_facts`; `capability_readiness` (runtimes) | Markers + Git read-only queries |
| Local lexical search | ✗ → **✓ P0** | `workspace_registry.search` (SQLite FTS5, LIKE fallback) | Only active roots |
| Semantic search / embeddings | ~ | `app/modules/leadhunter/embeddings`, `workspace_semantic` | Simulated by default, opt-in |
| Resume / context pack | ~ | `app/models/context_pack.py`, CLI `context` | Packs exist for missions; no workspace resume flow yet (P1) |
| Project diagnosis | ~ → **✓ P0** | `workspace_registry.workspace_doctor`; `doctor` (env) | New per-root deterministic checks |

## B. Mission / governance layer (G0–G4)

| Capability | Status | Where |
|---|---|---|
| Mission lifecycle (create/plan/run/approve) | ✓ | `mission_service`, `workflow_engine`, CLI |
| Human approval gates + RBAC actor | ✓ | `approval_service`, `workflow_engine.approve_step` |
| Budget reservations (G2) | ✓ | `budget_service`, `budget_reservations` |
| Action authorization (G3) | ✓ | `authorization_service`, `action_authorizations` |
| Reliable execution: outbox/leases/fencing (G4) | ✓ | `execution_service`, `execution_intents/attempts` |
| Audit trail | ✓ | `audit_events`, `audit_service` |
| Mission outcome | ~ → **✓ P0 (demo)** | `Mission.outcome`; was empty for simulated demo (fixed: outcome + digest) |
| Verifiable deliverables | ~ → **✓ P0** | `Deliverable` model; demo now persists a FINAL report + sha256 digest linked to `evidence_ids` |
| Signals / evidence | ✓ | `signal_service`, `signals`, `evidence` (auto-extraction on completion) |
| Simulated vs real provenance | ✓ | `LLM_PROVIDER=simulated`, `simulated: true` flags, `$0` |

## C. Interfaces

| Interface | Status | Notes |
|---|---|---|
| CLI (Typer) ~50 commands | ✓ | `backend/cli.py`; new `workspace` sub-app (P0) |
| REST API (FastAPI) | ✓ | `app/main.py`, routers (needs `[web]` extra) |
| Web UI (React/Vite) | ✓ | `frontend/` |
| MCP server (stdio, read-only) | ✗ | Design only (ADR-0004, roadmap P1) |
| Connectors (Meta / Hetzner / GitHub) | ~ | `connection_service`, `app/integrations/github.py`; no generic connector contract (P2) |
| Portable workspace manifest (export/import) | ✗ | Design only (roadmap P4) |

## D. Distribution / DX (v0.6.1)

| Capability | Status |
|---|---|
| `pip install` wheel (app package included) | ✓ (wheel not yet on PyPI — pending owner) |
| `conciencia setup --local` (SQLite, simulated, no keys) | ✓ |
| `conciencia doctor` states READY/DEGRADED/NOT_INITIALIZED/BLOCKED | ✓ |
| `conciencia demo` first simulated mission | ✓ |
| Cross-platform CI (Windows/Ubuntu/macOS) + Docker smoke | ✓ |
| No account registration required | ✓ |
