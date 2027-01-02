# GOVERNANCE_EVIDENCE_BASELINE.md

Conciencia Governance Core — G0 Evidence Baseline · 2026-12-26
Status: G0 read-only evidence refinement (no production enforcement changes; no deploy/push/share)

## 1. Evidence classification vocabulary (G0)

| Class | Meaning |
|---|---|
| **STATICALLY_CONFIRMED** | Code/commit/document inspection supports the claim. Not dynamic proof. |
| **DYNAMICALLY_REPRODUCED** | Reproduced in the isolated PostgreSQL harness (synthetic data, mocked tools). |
| **RESOLVED_AND_TESTED** | Implemented and covered by an existing automated test (and/or positive control). |
| **NOT_REPRODUCED** | Looked for, could not be reproduced. |
| **NOT_VERIFIED** | No evidence collected or capability not exercised (e.g. production runtime, exact external wording). |
| **OUT_OF_SCOPE** | Outside G0 scope or capability absent so it cannot be tested. |

Rule: a static finding is never upgraded to dynamic by inference. Every dynamic claim carries a
scenario id (S1–S12) from `GOVERNANCE_DYNAMIC_TEST_REPORT.md`.

## 2. Baselines

| Key | Baseline | Ref | Notes |
|---|---|---|---|
| B-public | `v2-refactor` | `383ac44` | Weaker governance: no `budget_service.py`, no `approval_service.py` |
| B-stab | `stabilization/ai-lounge-v1.1` | `23bfbe7` | Primary dynamic/static target (isolated worktree) |
| B-prod | Production deployment | `1f4ebf8` (image `sha256:29913824…`) | Read-only inspection only; schema `cp002econ01` (P0-A 2026-12-25) |
| B-docs | Review documentation | `08d99bf` | Prior governance evidence pack |

## 3. Master evidence register (finding → static → dynamic → classification)

| Ref | Claim | Static evidence (commit `23bfbe7` lines) | Static class | Dynamic test | Dynamic class | Overall |
|---|---|---|---|---|---|---|
| F1-a | Concurrent mission starts create duplicate runs | `mission_service.py:168` guard, `:192` run insert, status set later `:215`; no `with_for_update` anywhere | STATICALLY_CONFIRMED | **S2**: 2 threads, both loaded pre-state → `mission_runs_created=2`, `dispatch_calls=2` | DYNAMICALLY_REPRODUCED | **DYNAMICALLY_REPRODUCED** |
| F1-b | Concurrent approval consumption resumes twice | `workflow_engine.py:541` guard → `:566` commit, no lock | STATICALLY_CONFIRMED | **S3**: paused run, 2 threads → `dispatch_calls_after_gate=2` | DYNAMICALLY_REPRODUCED | **DYNAMICALLY_REPRODUCED** |
| F1-c | No actor identity / RBAC on approvals | `routers/workflows.py:158`, `routers/missions.py:172` (auth only); `approval_service.py:95` (no user arg); role checks only `routers/agents.py:118`, `routers/settings.py:69`, leadhunter search | STATICALLY_CONFIRMED | **S4**: member user POST approve → HTTP 200, step `approved`, `has_actor_field=false`; step keys: approval_token, approved_at, cost, error, output, status, step_index, step_name | DYNAMICALLY_REPRODUCED | **DYNAMICALLY_REPRODUCED** |
| F1-d | No idempotency for mission run | `mission_service.run_mission` creates new `MissionRun` each call; guard only `running`/`waiting_approval` (`:168`) | STATICALLY_CONFIRMED | **S10**: sequential second run on completed mission → HTTP 200 (re-executes; `sequential_duplicate_run_allowed=true`); budget same-key idempotency OK (`same_id=true`); re-approval blocked 400 | DYNAMICALLY_REPRODUCED | **DYNAMICALLY_REPRODUCED** (new sub-finding: completed mission can be re-run) |
| F1-e | Re-approving completed run re-executes | guard `workflow_engine.py:541`; test `tests/test_audit_hardening.py:109-136` | — | **S10**: second approval rejected (`no está esperando aprobación (status=completed)`) | RESOLVED_AND_TESTED | **RESOLVED_AND_TESTED** |
| F2-a | No payload hash / target binding on approval | `workflow_engine.py:87-105` gate writes status + random token; `:530-575` approve takes index+bool only; `approval_token` never read (grep: 1 occurrence, creation only) | STATICALLY_CONFIRMED | **S5**: workflow step changed `APPROVED-ACTION`→`MUTATED-AFTER-APPROVAL` after pause; approval executed mutated task (`dispatched_task="MUTATED-AFTER-APPROVAL"`) | DYNAMICALLY_REPRODUCED | **DYNAMICALLY_REPRODUCED** |
| F2-b | No TTL / revocation / single-use consume | No fields/endpoints (grep revoke/expires in approval paths = 0); `ActionAuthorization` grep = 0 | STATICALLY_CONFIRMED | **S6**: capability absent → cannot test | OUT_OF_SCOPE | **OUT_OF_SCOPE** (static confirmed absence) |
| F2-c | No uncertain/reconciling execution state | `MissionRun.status` strings only (`pending\|running\|waiting_approval\|completed\|failed\|cancelled`, `mission.py:112`); no reaper/lease (`grep lease/fencing` 0) | STATICALLY_CONFIRMED | **S9**: after simulated crash (exit 9) mission= running, mission_run= running, reservation= reserved, still reserved after 1 s | DYNAMICALLY_REPRODUCED | **DYNAMICALLY_REPRODUCED** |
| F3-a | No budget guard at all (public branch) | `git ls-tree v2-refactor` → no `budget_service.py` | STATICALLY_CONFIRMED | not run on v2-refactor (would be identical to a no-budget path) | NOT_VERIFIED (dynamic) | **STATICALLY_CONFIRMED** (public only) |
| F3-b | Pre-dispatch reservation (stabilization/prod) | `mission_service.py:199` `budget_service.authorize`; commit after run `:249-264`; release on exception/interrupt `:258-283`; prod has `budget_service.py` (9 refs) | — | **S1**: reservation `committed`, estimated 0.10, actual 0.01; run completed | RESOLVED_AND_TESTED | **RESOLVED_AND_TESTED** on the mission path |
| F3-c | Budget concurrency unsafe across workers | `budget_service.py:28` process-local `RLock`; docstring admits not distributed; prod 4 workers (`entrypoint.sh:14`) | STATICALLY_CONFIRMED | **S7**: 4 OS processes, limit 0.6, amount 0.4 → `granted_count=4`, `reserved_usd=1.6`, remaining −1.0 | DYNAMICALLY_REPRODUCED | **DYNAMICALLY_REPRODUCED** |
| F3-d | Alternate dispatch paths bypass budget | `budget_service` referenced only from `mission_service.py` (+tests) | STATICALLY_CONFIRMED | **S8**: `POST /workflows/{id}/run` → 200, 1 dispatch, **0 reservations**; `POST /agents/{id}/run` → 200, +1 dispatch, **0 reservations** | DYNAMICALLY_REPRODUCED | **DYNAMICALLY_REPRODUCED** |
| F3-e | Reservation stuck after crash | no expiry column (`models/budget.py`), no reaper | STATICALLY_CONFIRMED | **S9**: crash before/after mock external execution → `reserved` 0.5 USD retained; still reserved after 1 s | DYNAMICALLY_REPRODUCED | **DYNAMICALLY_REPRODUCED** |
| F4-a | Mutable events/logs | `models/workflow.py:53-54` JSON in place; `_log_event` appends (`workflow_engine.py:507`); `mission_service.py:374` copies to `run.logs`; `system_logger.py:14` deque(200) | STATICALLY_CONFIRMED | **S11**: `workflow_runs.events` contains approval_required/approved; readable; not immutable (mutation demonstrated by design of the model, not by a write test) | STATICALLY_CONFIRMED (no tamper test) | **STATICALLY_CONFIRMED** |
| F4-b | Approvals not in audit_events / weak linkage | `approval_service.py` no `audit()`; `models/signal.py` evidence FKs only signal; no approval link column | STATICALLY_CONFIRMED | **S11**: after gate approval: `audit_events_total=0`, `audit_events_with_approval=0`; evidence columns = id, signal_id, kind, content, source, created_at; `has_approval_link_column=false`; signals/evidence→mission link works (1 signal, 2 evidence, mission evidence_ids filled) | DYNAMICALLY_REPRODUCED | **DYNAMICALLY_REPRODUCED** |
| F4-c | Referential integrity authorization↔execution↔evidence | no authorization table; approval lives in `step_results` JSON; Signal/Evidence FKs only to mission/signal | STATICALLY_CONFIRMED | **S11** (no approval link column) | DYNAMICALLY_REPRODUCED | **DYNAMICALLY_REPRODUCED** |
| F5 | Public claims vs enforced capabilities | `GOVERNANCE_CLAIMS_ALIGNMENT.md` K1–K10; website fetched 2026-12-26; README lines 48-52,105,110 | STATICALLY_CONFIRMED | document analysis only | OUT_OF_SCOPE (dynamic) | **STATICALLY_CONFIRMED** |
| Ctl-guard | `approval_policy` not enforced | `docs/SECURITY.md:54-55`; no reader in engine | STATICALLY_CONFIRMED | **S12** negative control: mission with no approval flag runs to completion (not paused); no-budget mission `enforced=false` and authorize(1000) granted — harness flags absence (safe failure) | (negative control) PASS_NEGATIVE_CONTROL_DETECTED | **STATICALLY_CONFIRMED** |

## 4. Dynamic evidence register (one line per scenario)

From `docs/external-governance-review/evidence/dynamic_harness_results.json`
(commit `23bfbe7`, disposable PostgreSQL 17.4, 2026-12-26T21:47Z):

| ID | Scenario | Verdict | Key observation |
|---|---|---|---|
| S1 | Positive control: valid mission via API | **PASS** | 200; completed; 1 run; reservation committed (0.1→0.01); 1 dispatch |
| S2 | Concurrent mission start | **VIOLATION** | 2 MissionRuns created; 2 dispatches |
| S3 | Concurrent approval consumption | **VIOLATION** | 2 dispatches after one gate |
| S4 | Unauthorized approver (role `member`) | **VIOLATION** | HTTP 200; step approved; no actor field |
| S5 | Changed action params after approval | **VIOLATION** | mutated task dispatched |
| S6 | Revoked/expired authorization | **OUT_OF_SCOPE** | no capability to test |
| S7 | Concurrent budget oversubscription (4 processes) | **VIOLATION** | 4 × 0.4 granted on 0.6 limit (1.6 reserved) |
| S8 | Alternative dispatch paths (workflow API, agent API, CLI) | **VIOLATION** | 0 reservations; CLI approves with no actor |
| S9 | Worker interruption before/after mock external effect | **VIOLATION** | reservation stays `reserved`; run stays `running`; no recovery |
| S10 | Duplicate request / retry | **VIOLATION** | 2nd sequential run → HTTP 200; idempotent authorize OK; re-approve blocked |
| S11 | Audit persistence & evidence linkage | **VIOLATION** | audit_events for approval = 0; evidence has no approval link; signal/evidence↔mission OK |
| S12 | Control disabled (negative control) | **PASS_NEGATIVE_CONTROL_DETECTED** | control absent → harness flags absence instead of passing silently |

## 5. What is RESOLVED_AND_TESTED (not to be reported as open findings)

- Re-approving a completed/failed run is rejected (guard `workflow_engine.py:541`; regression
  `tests/test_audit_hardening.py:109-136`; dynamic S10 re-approval rejected).
- Pending approvals single source of truth in stabilization `23bfbe7` (`approval_service.pending_gates`
  shared API/CLI) — static; **not present in production `1f4ebf8`** (read-only check).
- Pre-dispatch budget reservation on the mission-run path (S1 positive control; budget service
  commit/release semantics tested in `tests/test_budget_service.py`, `test_budget_resilience.py`,
  `test_mission_budget_wiring.py`).
- Budget reservation idempotency by `idempotency_key` (`tests/test_budget_service.py:88-96`, S10
  `idempotent_authorize_same_id=true`).
- Signal/Evidence linkage to mission (S11: 1 signal, 2 evidence, mission.evidence_ids populated).

## 6. NOT_VERIFIED / OUT_OF_SCOPE / limits

| Item | Class | Reason |
|---|---|---|
| Production runtime behaviour (`1f4ebf8`) | NOT_VERIFIED | Read-only inspection only; dynamic harness runs the stabilization code `23bfbe7` against a disposable DB |
| Exact verbatim wording/count of Harman's original findings | NOT_VERIFIED | Only the phase-prompt summary exists (see HARMAN_ORIGINAL_FINDINGS_MAPPING.md) |
| Expiry / revocation / single-use consumption | OUT_OF_SCOPE | No authorization record / endpoints exist at `23bfbe7` (nothing to exercise) |
| Tamper-evidence (hash chain / DB trigger) | NOT_VERIFIED dynamically | Static: not implemented; no target to test |
| Multi-process mission start / approval races | NOT_VERIFIED dynamically | Concurrency was thread-level (separate SQLAlchemy sessions, Postgres); budget race was cross-process (S7) |
| Daniel Fairbanks taxonomy (L4 / S1-S3 / 20-test checklist) | NOT_VERIFIED | Not present in the workspace; requested explicitly in DANIEL_ASSESSMENT_PACKET.md |
| Other LLM callers outside workflow (assistant/ask) budget coverage | STATICALLY_CONFIRMED (no budget_service reference) | `budget_service` grep restricted to mission_service/tests; not dynamically exercised |

## 7. Evidence artefacts

- Dynamic raw results: `docs/external-governance-review/evidence/dynamic_harness_results.json`
  and `dynamic_harness_run.log`
- Harness code: `scripts/governance_harness/{harness_common.py,run_dynamic_harness.py,worker_budget.py,worker_crash.py}`
- Methods and commands: `GOVERNANCE_DYNAMIC_TEST_REPORT.md`
- Original findings mapping: `HARMAN_ORIGINAL_FINDINGS_MAPPING.md`
- Prior static pack: `EXTERNAL_GOVERNANCE_ARCHITECTURE.md`, `GOVERNANCE_CONTROL_MATRIX.md`,
  `HARMAN_FINDINGS_VALIDATION.md`, `APPROVAL_BUDGET_AUDIT_DATAFLOW.md` (commit `08d99bf`)
