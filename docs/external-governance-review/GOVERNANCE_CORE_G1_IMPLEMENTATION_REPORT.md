# GOVERNANCE_CORE_G1_IMPLEMENTATION_REPORT.md

Conciencia Governance Core — G1 Atomic Authorization Hardening · 2026-12-26
Scope: local implementation + isolated testing only. No production deploy, external sharing,
publishing or remote push (all remain unauthorized).

## 1. Baselines and G1 branch

| Item | Ref |
|---|---|
| Public branch | `383ac44` |
| Production (read-only, unchanged) | `1f4ebf8` |
| Stabilization commit | `23bfbe7` |
| External review docs | `08d99bf` |
| G0 evidence baseline | `28242dc` |
| **G1 branch** | `governance/g1-atomic-authorization` |
| **G1 implementation commit** | `4516b918b7b306bd434f883da15e983787476faa` (`4516b91`) |
| G1 docs commit | see final section (same branch) |

G0 evidence files and the G0 harness were preserved (only `run_dynamic_harness.py` gained
backward-compatible G1 actor handling + pass semantics; G0 result JSON untouched).

## 2. What changed (by prompt phase)

### P0-A — Mission state transition atomicity

`backend/app/services/mission_service.py`, `backend/app/models/mission.py`,
`backend/app/routers/missions.py`, `backend/alembic/versions/cp002g1a_mission_run_idempotency.py`

- **Explicit allowed transitions** (module constants):
  `MISSION_STARTABLE_STATUSES={draft,planned,ready,failed,cancelled}`,
  `MISSION_RERUNNABLE_STATUSES={completed}`, `MISSION_ACTIVE_STATUSES={running,waiting_approval,paused}`.
  Active → rejected; completed without rerun → rejected with explicit message; other → rejected.
- **Atomic compare-and-set**: `UPDATE missions SET status='running', started_at=now WHERE id=? AND status IN (allowed)`;
  `rowcount != 1` → `MissionConflictError` (HTTP 409). The row lock lives only in this transaction —
  it is released before provider execution.
- **Single-winner**: concurrent requests → exactly one `MissionRun` and one dispatch (G0 S2 PASS).
- **No accidental sequential re-execution**: a completed mission cannot be run without `rerun=True`
  (G0 S10 PASS; second call HTTP 400 with explicit message).
- **Explicit authorized rerun**: `rerun=True` requires an actor with approver role
  (`approval_service.require_rerun_authority`); allowed only from `completed`.
- **Request-level idempotency**: `MissionRun.idempotency_key` (nullable, unique index) +
  `Idempotency-Key` header on `POST /missions/{id}/run` + `--idempotency-key` on CLI. Replays return
  the existing run for the same mission; reuse on another mission → error; concurrent same-key → one run.
- **Audit**: `mission_state_changed` AuditEvent written in the same transaction as the CAS
  (`commit=False` then single commit).
- New migration `cp002g1a` (down_revision `cp002econ01`): add `mission_runs.idempotency_key`
  VARCHAR(160) + unique index `ix_mission_runs_idempotency_key`. Additive and reversible.

### P0-B — Approval identity and atomic consumption

`backend/app/services/approval_service.py`, `workflow_engine.py`, `mission_service.py`,
`routers/missions.py`, `routers/workflows.py`, `cli.py`

- **Centralized authorization in `approval_service`**:
  `APPROVER_ROLES={admin,owner,ceo}`, `AuthorizationError`, `normalize_actor`,
  `require_approver(actor, action)`, `require_rerun_authority(actor)`, `actor_from_username(db, username)`.
  Fail-closed when actor is missing, inactive or has an unauthorized role.
- **Service boundary**: `approve_gate(..., actor=..., idempotency_key=...)` requires an actor;
  `approve_mission_step` and `workflow_engine.approve_step` also require the actor.
- **API**: `POST /workflows/runs/{id}/approve` and `POST /missions/{id}/approve` pass
  `current_user`, accept `Idempotency-Key`; 403 on `AuthorizationError`, 400 on invalid state,
  409 on mission conflict.
- **CLI**: `conciencia approve|reject` require `--actor <username>` (or `CONCIENCIA_ACTOR`),
  resolved against the DB (`actor_from_username`), no implicit privileged bypass; missing → exit 1.
  `conciencia mission run` gained `--rerun`, `--actor`, `--idempotency-key`.
- **Atomic consumption**: `workflow_engine.approve_step` locks the row
  (`SELECT ... FOR UPDATE` + `populate_existing`), re-checks `status == paused`, mutates in the
  same transaction, commits, then (released lock) resumes `execute_workflow`.
  Second concurrent consumer gets `ValueError(... no está esperando aprobación ...)`;
  G0 S3 PASS (1 resume).
- **Idempotent duplicate approval**: same `Idempotency-Key` + same decision on the decided step →
  returns the run without re-execution; a different key on consumed state → ValueError.
- **Rejected invalid states**: completed/cancelled/consumed states rejected (existing guard kept,
  now inside locked transaction).
- **Actor stored**: `step_results[*].approved_by = {id, username, role}`.

### P0-C — Transactional approval audit

`workflow_engine.py`, `mission_service.py`

- `approve_step` writes `AuditEvent` (`approval_granted` / `approval_rejected`) with `commit=False`
  in the SAME transaction as the step/run state change (`previous_state`, `resulting_state`,
  workflow_run, step, approval_ref, decision, decided_at, actor, idempotency_key, correlation).
- `_sync_mission_run(..., audit_transitions=True)` writes `mission_state_changed` AuditEvent
  (`previous_state` → `resulting_state`, reason `approval_decision`, actor, workflow_run id) in the
  same transaction as the mission status update.
- Rollback safety: audit is added before the single commit; a failure triggers `db.rollback()`
  (test `test_transaction_rollback_leaves_no_audit`).
- **No tamper-evidence claim**: `audit_events` remains append-only by convention only (no DB
  constraint/hash chain); documented as G2.

### P0-D — Execution path inventory

`docs/external-governance-review/GOVERNANCE_EXECUTION_PATH_INVENTORY.md` updated: mission/approval
entry points (API + CLI) now route through the centralized `approval_service` authorization;
remaining budget and action-binding bypasses listed (unchanged, G2/G3).

## 3. Changed files (G1 commit `4516b91`)

```
 backend/app/models/mission.py                         |   3 +   (idempotency_key)
 backend/app/services/approval_service.py              | 103 +   (actor/RBAC/errors/approve_gate)
 backend/app/services/mission_service.py               | 235 +   (CAS, rerun, idempotency, audit)
 backend/app/services/workflow_engine.py               | 114 +   (locked atomic approve + audit)
 backend/app/routers/missions.py                       |  36 +   (rerun/idempotency/actor, 403/409)
 backend/app/routers/workflows.py                      |  18 +   (actor/idempotency, 403)
 backend/cli.py                                        |  46 +   (--actor, --rerun, --idempotency-key)
 backend/alembic/versions/cp002g1a_mission_run_idempotency.py | new
 backend/tests/test_governance_g1_pg.py                | new (11 PG regression tests)
 backend/tests/conftest.py                             |  30 +   (approver_headers fixture)
 backend/tests/test_audit_hardening.py/test_cli.py/test_missions.py/
 backend/tests/test_observability.py/test_workflows.py/test_workflows_parallel.py | tests use approver actor
 scripts/governance_harness/run_dynamic_harness.py     |  59 +-  (G1 actor compat + pass semantics)
```

## 4. Migration

- Revision: `cp002g1a` (down_revision `cp002econ01`) — additive `mission_runs.idempotency_key`
  + unique index.
- Validated on a disposable PostgreSQL 17 DB (`mc_gov_g1mig`): simulated pre-G1 schema → stamp
  `cp002econ01` → `alembic upgrade head` (column + unique index present, version `cp002g1a`) →
  `alembic downgrade cp002econ01` (column removed) → `alembic upgrade head` again. `alembic heads`
  shows a single head `cp002g1a`.
- Not applied to production (deployment is unauthorized).

## 5. Acceptance criteria — result

| Criterion | Result | Evidence |
|---|---|---|
| G0 S2 passes | PASS | `evidence/g1_harness_after.json` S2 (1 run, 1 dispatch; second thread `MissionConflictError`) |
| G0 S10 passes | PASS | S10: second run HTTP 400 "completada; rerun explícito autorizado"; idempotent authorize OK |
| Concurrent duplicate requests do not produce duplicate runs | PASS | S2 + `test_concurrent_mission_start_single_winner`, `test_concurrent_duplicate_idempotency_key_single_run` |
| Valid explicitly authorized reruns remain possible | PASS | `test_invalid_state_transitions_and_explicit_rerun` (rerun with admin → new run; no actor/member → AuthorizationError) |
| G0 S3 passes | PASS | S3 (1 resume, second thread `ValueError ... status=running`) |
| G0 S4 passes | PASS | S4: member approve → HTTP 403, step stays `waiting_approval` |
| Concurrent approvals → one authorized resume | PASS | S3 + `test_concurrent_approval_single_resume` |
| Unauthorized actors cannot approve | PASS | S4 + `test_unauthorized_approver_rejected`, `test_missing_actor_identity_rejected` |
| Valid authorized approvals remain functional | PASS | S1/S10/S11 + `test_authorized_approval_and_audit_persistence`; existing approval tests updated to approver role |
| Approval decisions appear in persistent audit events | PASS | S11 (`audit_events_with_approval` 0→1); `test_authorized_approval_and_audit_persistence` |
| State change + audit transactionally consistent | PASS | same-transaction commit; `test_transaction_rollback_leaves_no_audit` |
| G0 S11 reassessed; remaining evidence-linkage limitation documented | PASS with limitation | S11 PASS; `has_approval_link_column=false` — `Evidence` still has no approval/authorization FK (G2) |

## 6. Out of scope / remaining (documented, not claimed resolved)

- S5 changed action after approval (payload hashing/target binding) — G2.
- S7 concurrent budget oversubscription, S8 budget bypass paths, S9 crash recovery / no reaper — G2/G3.
- `Mission.approval_policy` enforcement, evidence→approval referential link, tamper-evident audit,
  outbox, distributed worker fencing, multi-tenant — G2/G3 (see G2 plan).
- Production remains on `1f4ebf8`; G1 is a local branch (not deployed, not pushed).

## 7. Rollback considerations

- Code: revert commit `4516b91` on the branch (no production impact — not deployed).
- Schema: `alembic downgrade cp002econ01` drops `mission_runs.idempotency_key` + unique index
  (validated on disposable PG). Leaving the nullable column after a code rollback is harmless.
- Behaviour: the G1 API surface is additive/backwards-compatible except approval now requires an
  approver-role actor and completed missions require explicit authorized rerun (intended).
- No production data was touched.

## 8. Local readiness verdict

**GO — G1 local readiness.** All G1 acceptance criteria are met in the isolated
PostgreSQL harness and regression tests; the complete application suite is green (460 passed,
1 skipped — the skip is the PG-only module when `GOV_TEST_DATABASE_URL` is unset). G1 is **not**
deployed, pushed, published or shared; G2 remains pending explicit approval.
