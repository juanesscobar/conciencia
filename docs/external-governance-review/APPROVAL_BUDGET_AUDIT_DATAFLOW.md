# APPROVAL_BUDGET_AUDIT_DATAFLOW.md

Conciencia — External Governance Review · 2026-12-26 · READ-ONLY

End-to-end data flow for approvals, budget reservations, cost records and audit evidence, as
implemented at `23bfbe7`. Transaction boundaries are marked `COMMIT`. Gaps are referenced to
`GOVERNANCE_CONTROL_MATRIX.md` (C-IDs).

## 1. Mission run (happy path)

```mermaid
sequenceDiagram
    participant U as Caller (JWT or CLI)
    participant R as routers/missions.py
    participant MS as mission_service
    participant BS as budget_service
    participant WE as workflow_engine
    participant AD as adapter (generic/openclaw)
    participant LLM as llm_harness
    participant DB as DB (missions, mission_runs, workflow_runs, budget_reservations, cost_records)

    U->>R: POST /api/v1/missions/{id}/run (or CLI `mission run`)
    R->>MS: run_mission(db, mission)
    MS->>DB: read mission.status
    alt status in (running, waiting_approval)
        MS-->>R: ValueError -> 400
    end
    MS->>DB: INSERT MissionRun(status=running) COMMIT  [no lock/version]
    MS->>BS: authorize(estimate_usd, idempotency_key="mission-run:{mid}:{run_id}")
    BS->>DB: read SUM(reserved/committed) -> INSERT BudgetReservation(reserved) COMMIT  [RLock only]
    MS->>DB: UPDATE mission.status=running COMMIT
    MS->>WE: execute_workflow(workflow_id, mission_ctx)
    WE->>DB: step loop: step_results / events updates COMMIT (per step/event)
    WE->>AD: dispatch_task(identity, task, context)
    AD->>LLM: run_with_harness (retry/fallback)
    LLM->>DB: CostTracker._persist -> INSERT CostRecord COMMIT (best-effort, no mission_id)
    LLM-->>AD: HarnessResult(usage)
    AD-->>WE: DispatchResult(usage/tokens/cost)
    WE->>DB: step_results append (cost/tokens/meta) COMMIT
    WE-->>MS: WorkflowRun
    MS->>DB: _sync_mission_run -> MissionRun.status/logs/tokens/cost_usd, mission.status COMMIT
    MS->>BS: commit(reservation_id, actual=run.cost_usd.total) or release(...)
    BS->>DB: UPDATE BudgetReservation(committed/released) COMMIT
    MS-->>R: MissionRun
```

Notable boundaries/gaps:
- `mission_service.py:168` → `:192` → `:215`: the status guard, run creation, reservation and
  status update are **separate commits**. Two concurrent callers can both pass the guard (C3).
- `mission_service.py:199` authorize happens **before** provider dispatch (pre-dispatch hold) — good —
  but only for the mission path (C13); `routers/workflows.py:111` and `routers/agents.py:208`
  dispatch without a reservation (C12).
- Budget concurrency relies on `threading.RLock` (`budget_service.py:28`) and a read-then-insert
  sequence without DB row/advisory locks (C14). 4 workers in production.
- The reservation is keyed by `idempotency_key` unique constraint (`models/budget.py:21`), but the
  key embeds the freshly created `run.id`, so it only deduplicates retries of the same run.
- No expiry/lease; crash after authorize leaves `reserved` forever (C18). No reaper.

## 2. Approval gate → approval → resume

```mermaid
sequenceDiagram
    participant WE as workflow_engine
    participant DB as DB (workflow_runs)
    participant U as Approver (web JWT or CLI)
    participant AP as approval_service
    participant MS as mission_service

    WE->>DB: step has approval:true -> append step_results{waiting_approval, approval_token}; run.status=paused; wf.status=paused COMMIT
    Note over WE,DB: approval_token generated at workflow_engine.py:95 and never validated
    U->>AP: approve_gate(workflow_run_id, step_index, approved)  [no user/actor]
    AP->>DB: read paused WorkflowRun + waiting step
    alt mission-linked (MissionRun.workflow_run_id)
        AP->>MS: approve_mission_step(mission_id, step_index, approved)
        MS->>DB: call workflow_engine.approve_step
    else not mission-linked
        AP->>WE: approve_step(db, run, step_index, approved)
    end
    WE->>DB: check run.status == paused; mutate step status approved/rejected; current_step=step+1; run.status=running COMMIT
    WE->>DB: _log_event(approval_approved) COMMIT (separate transaction; no AuditEvent)
    alt approved
        WE->>WE: execute_workflow(...) resumes from current_step (step after gate)
        WE->>DB: subsequent steps / costs / events
    else rejected
        WE-->>U: run.status=cancelled
    end
```

Gaps: no approver identity/role (C7), no payload/target/digest binding (C8), no expiry/revocation/
single-use consume (C9), no execution-time revalidation (C10), no `AuditEvent` for approval (C22),
decision audit is a second transaction (C24), concurrent approval race (C6).

## 3. Data model touchpoints (actual tables)

| Table | Written by | Mutability | Notes |
|---|---|---|---|
| `missions` (`models/mission.py:36`) | `mission_service`, `plan_mission`, `_sync_mission_run` | status/budget/approval_policy/outcome JSON | `approval_policy` not read by engine (C11) |
| `mission_runs` (`:100`) | `run_mission`, `_sync_mission_run` | `status`, `logs` (copy of events), `tokens`, `cost_usd`, `external_costs` JSON | no lease/worker_id |
| `workflow_runs` (`models/workflow.py:46`) | `workflow_engine` | `step_results`, `events` JSON arrays in place | mutable; single row holds all history (C23) |
| `workflows` (`:17`) | `create_workflow` | `definition` JSON | approval gates defined per step |
| `budget_reservations` (`models/budget.py:16`) | `budget_service` | `status` reserved→committed/released | unique `idempotency_key`; no expiry |
| `cost_records` (`models/cost_record.py:15`) | `CostTracker._persist` | append-only inserts | best-effort (C17); no mission/project columns at `23bfbe7` |
| `audit_events` (`models/audit.py:18`) | `audit()` helper | append by convention | approvals not written (C22); no tamper evidence (C21) |
| `signals` / `evidence` (`models/signal.py:33,73`) | `signal_service`, webmcp promote | append | FK to mission/signal; no approval/decision link (C25) |
| `system logs` | `system_logger.py:14` | in-memory deque (200) | volatile (C26) |

## 4. RFC target vs current (binding contract)

`APPROVAL_CONTRACT_REVIEW.md` proposes an `ActionAuthorization` record with canonical snapshot,
digest, lifecycle, approver/revoker identities, expiry, consumed-at, idempotency key, row version,
and execution-time revalidation. **None of it exists in `backend/`** (`ActionAuthorization` grep = 0).
The approval gate today is the legacy `approval:true` review gate that the RFC explicitly keeps as
"compatible legacy review gate".

## 5. Where the audit trail is incomplete today

1. Approval decisions exist only inside the mutable `step_results` JSON (no actor, no digest).
2. Budget increase approval writes `AuditEvent` (`budget_service.py:228`) but is not exposed through
   an authenticated route with role enforcement (C20).
3. Cost records and budget reservations are not correlated with a mission (`CostRecord` lacks the
   key at `23bfbe7`; schema-only columns added 2026-12-25 by P0-A are not populated by the deployed
   `1f4ebf8` app).
4. Events are append-by-convention into the same JSON field.
