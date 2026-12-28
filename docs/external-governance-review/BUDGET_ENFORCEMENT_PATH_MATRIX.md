# BUDGET_ENFORCEMENT_PATH_MATRIX.md

Conciencia Governance Core — G2 budget enforcement path matrix (as implemented at `58c2495`)
2026-12-26 · Legend: ENFORCED = reservation created + settled/released through the unified boundary ·
PARTIAL = conditional/known gap · EXCLUDED = not covered (documented, not claimed) · n/a.

## 1. Cost-bearing dispatch paths

| # | Path (entry point) | Operation / scope | Estimate | Reservation | Settlement | Status |
|---|---|---|---|---|---|---|
| P1 | `POST /api/v1/missions/{id}/run` → `mission_service.run_mission` | `mission_run` / `mission:<uuid>` | budget `estimate_usd` (or 0) | ✓ authorize before workflow; held `reserved` while mission `waiting_approval` | ✓ settled on completion (`settle` actual from run cost); released on failure | **ENFORCED** |
| P2 | `POST /api/v1/missions/{id}/approve` (approval resume) → `approve_mission_step` | same mission reservation (`mission-run:{mission}:{run}`) | — | reuse of held reservation | settles on completion, releases on reject/failure | **ENFORCED** |
| P3 | `POST /api/v1/workflows/{wf_id}/run` → `run_wf` | `workflow_run` / `workflow:<wf id>` | Σ step `max_cost` (0 if none) | ✓ `authorize_dispatch` before `execute_workflow`; 402 on denied | ✓ settle actual step costs; release pre-dispatch failure; uncertain on ambiguous exception | **ENFORCED** |
| P4 | `POST /api/v1/agents/{agent_id}/run` → `run_agent` | `agent_run` / `agent:<agent id>` | `agent.cost_per_execution` (default 0) | ✓ before adapter dispatch; 402 on denied | ✓ settle usage cost; release/uncertain on failure | **ENFORCED** |
| P5 | CLI `conciencia mission run` | as P1 | as P1 | ✓ (mission_service) | ✓ | **ENFORCED** |
| P6 | CLI `conciencia workflow run` | as P3 | as P3 | ✓ `authorize_dispatch`; optional `--idempotency-key` | ✓ settle actual; release on exception | **ENFORCED** |
| P7 | CLI `conciencia agent run` | as P4 | as P4 | ✓ before dispatch; optional `--idempotency-key` | ✓ settle usage; release/uncertain | **ENFORCED** |
| P8 | Runtime adapters (generic LLM harness, openclaw CLI, external CLI override `run_in_runtime`) | inside enclosing P1/P3/P4 | n/a | covered by enclosing reservation (no direct adapter entry point) | settled by enclosing path | **ENFORCED by containment** |
| P9 | WebMCP step (`workflow_engine._run_webmcp_step`) and parallel block children | inside enclosing workflow/mission reservation | n/a | covered by enclosing reservation | settled by enclosing path | **ENFORCED by containment** |
| P10 | Workflow paused at approval gate → resumed after approve (`approve_run`, non-mission workflow) | workflow scope | — | initial reservation settled at pause; resumed continuation **not re-reserved** | — | **PARTIAL — documented gap (G3/G4)** |
| P11 | `POST /api/v1/assistant` / `ask` LLM path (`ask_service`) | — | — | ✗ no reservation | — | **EXCLUDED (identified, not claimed)** |
| P12 | `POST /api/v1/economics/external-cost` | cost record only (no dispatch) | — | ✗ no reservation (not a dispatch; records external cost on a MissionRun) | — | **EXCLUDED (not a dispatch)** |
| P13 | Direct DB scripts / non-API/CLI mutations | — | — | ✗ | — | **EXCLUDED (outside application boundary)** |

## 2. Budget scopes

| Scope | Limit source | Applies to | Enforced |
|---|---|---|---|
| `mission:<uuid>` | `Mission.budget.cost_limit`/`max_cost_usd`/`usd_limit` | P1/P2/P5 | ENFORCED |
| `workflow:<id>` / `agent:<id>` | optional `scope_limit_usd` (API param) — no intrinsic limit by default | P3/P4/P6/P7 | ENFORCED when a limit/global is set; reservation still required otherwise |
| `global` | `Setting budget.global_limit_usd` (env `GOVERNANCE_GLOBAL_BUDGET_USD` fallback) | all paths above (sum of all active reservations) | ENFORCED |

Lock ordering: sorted scope keys (e.g. `global` before `mission:<uuid>`) — deterministic; G2-12
checked concurrent authorizations across two missions with a global limit (no deadlock).

## 3. What G2 changed vs G1 (path-level)

| Path | G1 | G2 |
|---|---|---|
| P1 mission run | budget authorize on mission path; settled at approval pause; no approval continuation guard | keeps reservation reserved during approval; settles/releases at approval completion; actor + attribution |
| P3 workflow run API | no budget (S8 bypass) | reservation + settle + 402 deny |
| P4 agent run API | no budget (S8 bypass) | reservation + settle + 402 deny |
| P6/P7 CLI workflow/agent run | no budget | reservation + settle |
| P2 mission approve | no settlement | settles/releases held reservation on approval outcome |

## 4. Verification references

- Original harness after: S7 PASS (1×0.4 granted under 0.6), S8 PASS (workflow API 1 reservation,
  agent API 2 reservations); S2/S3/S4/S10/S11 still PASS.
- G2 harness: G2-2 (S7 no-widen + adversarial widen), G2-3 stress (10×0.1 vs 0.5 → 5/0.5),
  G2-4 S8, G2-5/6/7 idempotency, G2-8 rollback, G2-9 release, G2-10 uncertain, G2-11 over-estimate,
  G2-12 scopes, G2-13 missing storage, G2-14 G1 regression — 14/14 PASS.
- PG tests: `tests/test_governance_g2_pg.py` (13 passed), `test_governance_g1_pg.py` (11 passed).

## 5. Known limitations carried forward (not claimed)

- No hard cap where provider worst-case cost is unbounded before dispatch (see contract §9).
- No automatic expiry/reaper for stale `reserved`; `uncertain` is never auto-released (G4).
- P10 resumed workflow continuation gap.
- P11 assistant/ask path excluded from the enforcement claim (documented above).
- No outbox / worker fencing (G4).
